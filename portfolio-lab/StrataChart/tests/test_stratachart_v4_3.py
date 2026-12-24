"""Automated verification suite for StrataChart v4.3 (28 tests, unittest/pytest compatible)."""
import math, tempfile, unittest
from pathlib import Path
import numpy as np
import pandas as pd

from stratachart.binance_rate_limit import BudgetState, agg_trades_weight, klines_weight
from stratachart.sequence_engine import AggTradeEvent, KlineEvent, SequenceDomainRouter, IngestStatus, StreamDomain
from stratachart.journal import AppendOnlyJournal
from stratachart.bars_parity import expected_inclusive_bar_count, aggregate_trades_to_ohlcv, verify_ohlcv_parity
from stratachart.volatility_research import ridge_ols_fit, ridge_ols_predict, ewma_forecast, block_bootstrap_ci, cohens_kappa, classify_regime, qlike_loss
from stratachart.profiler_renderer import escape_html, decimate_ohlc_minmax, percentile_summary_us


def _agg(sym, aid, gen=0, price=100.0, qty=1.0, ts=1760000000000):
    return AggTradeEvent(sym, aid, aid, aid, price, qty, ts + aid, ts + aid + 1, False, gen)


def _kline(sym, open_ms, f=1, L=10, o=100.0, h=105.0, l=99.0, c=103.0, v=10.0, gen=0, closed=True):
    return KlineEvent(sym, "1h", open_ms, open_ms + 3599999, f, L, o, h, l, c, v, v * c, 10, 5.0, 5.0 * c, closed, open_ms + 3600000, gen)


class TestStrataChartV43(unittest.TestCase):
    def test_01_multi_symbol_isolation(self):
        r = SequenceDomainRouter()
        self.assertEqual(r.ingest_agg_trade(_agg("BTCUSDT", 10)), IngestStatus.ACCEPTED)
        self.assertEqual(r.ingest_agg_trade(_agg("ETHUSDT", 1)), IngestStatus.ACCEPTED)
        self.assertEqual(r.ingest_agg_trade(_agg("SOLUSDT", 500)), IngestStatus.ACCEPTED)
        self.assertEqual(r.states["BTCUSDT"].get_wm(StreamDomain.AGG_TRADE).committed_id, 10)
        self.assertEqual(r.states["ETHUSDT"].get_wm(StreamDomain.AGG_TRADE).committed_id, 1)

    def test_02_aggtrade_and_kline_domain_isolation(self):
        r = SequenceDomainRouter()
        r.ingest_agg_trade(_agg("BTCUSDT", 1000))
        self.assertEqual(r.ingest_kline(_kline("BTCUSDT", 1760000000000, f=50, L=60)), IngestStatus.ACCEPTED)
        self.assertEqual(r.states["BTCUSDT"].get_wm(StreamDomain.AGG_TRADE).committed_id, 1000)
        self.assertEqual(r.states["BTCUSDT"].get_wm(StreamDomain.KLINE, "1h").committed_id, 1760000000000)

    def test_03_duplicate_dropped(self):
        r = SequenceDomainRouter()
        self.assertEqual(r.ingest_agg_trade(_agg("BTCUSDT", 5)), IngestStatus.ACCEPTED)
        self.assertEqual(r.ingest_agg_trade(_agg("BTCUSDT", 5)), IngestStatus.DUPLICATE_DROPPED)
        self.assertEqual(r.ingest_agg_trade(_agg("BTCUSDT", 4)), IngestStatus.DUPLICATE_DROPPED)

    def test_04_gap_holds_watermark(self):
        r = SequenceDomainRouter()
        r.ingest_agg_trade(_agg("BTCUSDT", 10))
        self.assertEqual(r.ingest_agg_trade(_agg("BTCUSDT", 15)), IngestStatus.GAP_HELD)
        wm = r.states["BTCUSDT"].get_wm(StreamDomain.AGG_TRADE)
        self.assertTrue(wm.held)
        self.assertEqual(wm.committed_id, 10)
        self.assertEqual(wm.gap_expected_from, 11)
        self.assertEqual(wm.gap_observed_to, 14)

    def test_05_held_watermark_blocks_later_single_step_until_atomic_recovery(self):
        r = SequenceDomainRouter()
        r.ingest_agg_trade(_agg("BTCUSDT", 10))
        r.ingest_agg_trade(_agg("BTCUSDT", 13))
        self.assertEqual(r.ingest_agg_trade(_agg("BTCUSDT", 11)), IngestStatus.GAP_HELD)

    def test_06_atomic_bootstrap_handoff_success(self):
        r = SequenceDomainRouter()
        r.begin_bootstrap("BTCUSDT")
        self.assertEqual(r.ingest_agg_trade(_agg("BTCUSDT", 102)), IngestStatus.BUFFERED)
        self.assertEqual(r.ingest_agg_trade(_agg("BTCUSDT", 103)), IngestStatus.BUFFERED)
        self.assertEqual(r.ingest_agg_trade(_agg("BTCUSDT", 104)), IngestStatus.BUFFERED)
        res = r.commit_rest_bootstrap("BTCUSDT", [_agg("BTCUSDT", 100), _agg("BTCUSDT", 101), _agg("BTCUSDT", 102)])
        self.assertEqual(res["status"], "committed")
        self.assertFalse(res["held"])
        self.assertEqual(res["committed_id"], 104)
        self.assertEqual(res["rest_applied"], 3)
        self.assertEqual(res["buffer_applied"], 2)

    def test_07_atomic_bootstrap_splice_gap_holds_watermark(self):
        r = SequenceDomainRouter()
        r.begin_bootstrap("BTCUSDT")
        r.ingest_agg_trade(_agg("BTCUSDT", 105))
        res = r.commit_rest_bootstrap("BTCUSDT", [_agg("BTCUSDT", 100), _agg("BTCUSDT", 101)])
        self.assertEqual(res["status"], "failed_splice_gap")
        self.assertTrue(res["held"])
        self.assertIsNone(r.states["BTCUSDT"].get_wm(StreamDomain.AGG_TRADE).committed_id)

    def test_08_atomic_bootstrap_empty_snapshot_fails_safely(self):
        r = SequenceDomainRouter()
        r.begin_bootstrap("ETHUSDT")
        res = r.commit_rest_bootstrap("ETHUSDT", [])
        self.assertEqual(res["status"], "failed_empty_snapshot")
        self.assertTrue(res["held"])

    def test_09_atomic_bootstrap_internal_gap_rejected(self):
        r = SequenceDomainRouter()
        r.begin_bootstrap("SOLUSDT")
        res = r.commit_rest_bootstrap("SOLUSDT", [_agg("SOLUSDT", 1), _agg("SOLUSDT", 3)])
        self.assertEqual(res["status"], "failed_internal_gap")
        self.assertTrue(res["held"])

    def test_10_generation_guard_drops_stale_ws_frames(self):
        r = SequenceDomainRouter()
        r.ingest_agg_trade(_agg("BTCUSDT", 1, gen=0))
        new_gen = r.bump_generation("BTCUSDT", "binance_infra_disconnect")
        self.assertEqual(new_gen, 1)
        self.assertEqual(r.ingest_agg_trade(_agg("BTCUSDT", 2, gen=0)), IngestStatus.STALE_GENERATION)
        self.assertEqual(r.ingest_agg_trade(_agg("BTCUSDT", 2, gen=1)), IngestStatus.ACCEPTED)

    def test_11_invalid_aggtrade_rejected(self):
        r = SequenceDomainRouter()
        self.assertEqual(r.ingest_agg_trade(_agg("btcusdt", 1)), IngestStatus.INVALID)
        self.assertEqual(r.ingest_agg_trade(_agg("BTCUSDT", 1, price=-5.0)), IngestStatus.INVALID)

    def test_12_invalid_kline_ohlc_invariant_rejected(self):
        r = SequenceDomainRouter()
        self.assertEqual(r.ingest_kline(_kline("BTCUSDT", 1000, o=100, h=101, l=102, c=100.5)), IngestStatus.INVALID)

    def test_13_rate_limit_dynamic_weights(self):
        self.assertEqual(agg_trades_weight(100), 5)
        self.assertEqual(agg_trades_weight(500), 25)
        self.assertEqual(agg_trades_weight(1000), 50)
        self.assertEqual(klines_weight(500), 2)
        with self.assertRaises(ValueError):
            klines_weight(1500)

    def test_14_rate_limit_429_and_418_backoff(self):
        b = BudgetState(max_weight_per_min=100)
        p429 = b.record_http_status(429, headers={"Retry-After": "15"}, now=10.0)
        self.assertEqual(p429, 15.0)
        ok, wait = b.can_consume(5, now=12.0)
        self.assertFalse(ok)
        self.assertGreater(wait, 10.0)
        p418 = b.record_http_status(418, headers={"Retry-After": "180"}, now=20.0)
        self.assertEqual(p418, 180.0)
        self.assertFalse(b.can_consume(5, now=100.0)[0])

    def test_15_rate_limit_safety_ceiling_enforced(self):
        b = BudgetState(max_weight_per_min=100, safety_ratio=0.85)
        b.consume(80, now=0.0)
        self.assertFalse(b.can_consume(10, now=1.0)[0])
        self.assertTrue(b.can_consume(10, now=61.0)[0])

    def test_16_journal_roundtrip_and_crc_recovery(self):
        with tempfile.TemporaryDirectory() as td:
            jp = Path(td) / "ev.ndjson"
            j = AppendOnlyJournal(jp)
            j.append({"symbol": "BTCUSDT", "id": 1})
            j.append({"symbol": "ETHUSDT", "id": 2})
            j.close()
            with open(jp, "a", encoding="utf-8") as fh:
                fh.write("2|00000000|corrupted_payload\n")
                fh.write("3|badcrc")
            rec = AppendOnlyJournal(jp).recover_index()
            self.assertEqual(rec["valid_records"], 2)
            self.assertEqual(rec["corrupt_skipped"], 2)
            self.assertEqual(len(rec["replay_sha256"]), 64)

    def test_17_inclusive_bar_count_formula(self):
        self.assertEqual(expected_inclusive_bar_count(0, 3600000 * 23, 3600000), 24)
        self.assertEqual(expected_inclusive_bar_count(3600000, 3600000, 3600000), 1)
        with self.assertRaises(ValueError):
            expected_inclusive_bar_count(100, 50, 10)

    def test_18_ohlcv_aggregation_and_parity_exact(self):
        trades = [
            {"agg_trade_id": 1, "trade_time_ms": 0, "price": 100.0, "quantity": 2.0, "is_buyer_maker": False},
            {"agg_trade_id": 2, "trade_time_ms": 1000, "price": 105.0, "quantity": 1.0, "is_buyer_maker": True},
            {"agg_trade_id": 3, "trade_time_ms": 2000, "price": 98.0, "quantity": 3.0, "is_buyer_maker": False},
            {"agg_trade_id": 4, "trade_time_ms": 3000, "price": 102.0, "quantity": 1.0, "is_buyer_maker": True},
        ]
        bars = aggregate_trades_to_ohlcv(trades, interval_ms=60000)
        self.assertEqual(float(bars.loc[0, "open"]), 100.0)
        self.assertEqual(float(bars.loc[0, "high"]), 105.0)
        self.assertEqual(float(bars.loc[0, "low"]), 98.0)
        self.assertEqual(float(bars.loc[0, "close"]), 102.0)
        self.assertEqual(float(bars.loc[0, "taker_buy_base"]), 5.0)
        self.assertTrue(verify_ohlcv_parity(bars, bars.copy())["parity_ok"])

    def test_19_ohlcv_parity_detects_drift(self):
        ref = pd.DataFrame([{"open_time_ms": 0, "open": 100.0, "high": 105.0, "low": 98.0, "close": 102.0, "volume": 7.0}])
        bad = ref.copy()
        bad.loc[0, "close"] = 102.05
        rep = verify_ohlcv_parity(bad, ref)
        self.assertFalse(rep["parity_ok"])
        self.assertEqual(rep["tolerance_mismatches"], 1)

    def test_20_ridge_ols_unpenalized_intercept(self):
        rng = np.random.default_rng(7)
        X = rng.normal(size=(200, 3))
        y = 5.0 + 2.0 * X[:, 0] - 1.0 * X[:, 1] + 0.5 * X[:, 2]
        beta = ridge_ols_fit(X, y, alpha=1e-6)
        pred = ridge_ols_predict(beta, X[:10])
        self.assertTrue(np.allclose(pred, y[:10], atol=1e-4))

    def test_21_ewma_forecast_is_causal(self):
        s = np.array([1.0, 2.0, 3.0, 100.0])
        f = ewma_forecast(s, lam=0.9)
        self.assertTrue(math.isnan(f[0]))
        self.assertAlmostEqual(f[1], 1.0)
        # Prediction at index 3 must NOT see value 100.0 at index 3
        self.assertLess(f[3], 5.0)

    def test_22_qlike_minimum_at_truth(self):
        yt = np.array([0.001, 0.002])
        self.assertTrue(np.allclose(qlike_loss(yt, yt), 0.0, atol=1e-12))
        self.assertTrue((qlike_loss(yt, yt * 1.5) > 0).all())

    def test_23_block_bootstrap_ci_deterministic(self):
        arr = np.linspace(0.0, 1.0, 200)
        m1, lo1, hi1 = block_bootstrap_ci(arr, block_len=10, n_boot=200, seed=42)
        m2, lo2, hi2 = block_bootstrap_ci(arr, block_len=10, n_boot=200, seed=42)
        self.assertEqual((m1, lo1, hi1), (m2, lo2, hi2))
        self.assertLessEqual(lo1, m1)
        self.assertLessEqual(m1, hi1)

    def test_24_cohens_kappa_perfect_and_random(self):
        self.assertAlmostEqual(cohens_kappa(["LOW", "HIGH", "LOW"], ["LOW", "HIGH", "LOW"]), 1.0)
        self.assertLess(cohens_kappa(["LOW", "HIGH", "LOW", "HIGH"], ["HIGH", "LOW", "HIGH", "LOW"]), 0.0)

    def test_25_fixed_regime_thresholds(self):
        self.assertEqual(classify_regime(0.20), "LOW")
        self.assertEqual(classify_regime(0.50), "NORMAL")
        self.assertEqual(classify_regime(0.80), "ELEVATED")
        self.assertEqual(classify_regime(1.30), "EXTREME")

    def test_26_decimation_preserves_wicks(self):
        o = np.full(1000, 100.0)
        h = np.full(1000, 102.0)
        l = np.full(1000, 98.0)
        c = np.full(1000, 101.0)
        h[42] = 250.0
        l[777] = 10.0
        d = decimate_ohlc_minmax(o, h, l, c, max_buckets=100)
        self.assertEqual(float(d["high"].max()), 250.0)
        self.assertEqual(float(d["low"].min()), 10.0)
        self.assertEqual(len(d["open"]), 100)

    def test_27_xss_escape_helper(self):
        raw = "<img src=x onerror=alert('xss')>"
        esc = escape_html(raw)
        self.assertNotIn("<img", esc)
        self.assertIn("&lt;img", esc)

    def test_28_percentile_summary_ordering(self):
        stats = percentile_summary_us([1000 * i for i in range(1, 101)])
        self.assertLessEqual(stats["p50_us"], stats["p95_us"])
        self.assertLessEqual(stats["p95_us"], stats["p99_us"])
        self.assertLessEqual(stats["p99_us"], stats["max_us"])


if __name__ == "__main__":
    unittest.main()
