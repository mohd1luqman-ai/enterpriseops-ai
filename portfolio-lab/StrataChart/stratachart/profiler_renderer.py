"""StrataChart v4.3 Layer 5: Latency/throughput profiler & wick-preserving 100k-bar decimation."""
from __future__ import annotations
import html
import time
from typing import Callable, Dict, List
import numpy as np


def escape_html(value: object) -> str:
    """Strict server/export-side HTML escaping helper (mirrors safe JS textContent rule)."""
    return html.escape(str(value), quote=True)


def decimate_ohlc_minmax(opens: np.ndarray, highs: np.ndarray, lows: np.ndarray, closes: np.ndarray, max_buckets: int = 1200) -> Dict[str, np.ndarray]:
    """Wick-preserving min-max envelope decimation for hardware-accelerated canvas rendering.

    Reduces e.g. 100,000 bars -> <= 1,200 pixel buckets while preserving exact per-bucket
    Open (first), High (max), Low (min), and Close (last) extrema.
    """
    n = len(opens)
    if n <= max_buckets:
        return {"open": opens, "high": highs, "low": lows, "close": closes}
    edges = np.linspace(0, n, max_buckets + 1, dtype=int)
    starts = edges[:-1]
    ends = edges[1:]
    valid = ends > starts
    starts, ends = starts[valid], ends[valid]
    o_out = opens[starts]
    c_out = closes[ends - 1]
    h_out = np.maximum.reduceat(highs, starts)
    l_out = np.minimum.reduceat(lows, starts)
    return {"open": o_out, "high": h_out, "low": l_out, "close": c_out}


def percentile_summary_us(latencies_ns: List[int]) -> Dict[str, float]:
    arr = np.asarray(latencies_ns, dtype=float) / 1000.0  # microseconds
    return {
        "p50_us": float(np.percentile(arr, 50)),
        "p95_us": float(np.percentile(arr, 95)),
        "p99_us": float(np.percentile(arr, 99)),
        "max_us": float(arr.max()),
        "mean_us": float(arr.mean()),
    }


def benchmark_ingest(router_factory: Callable, n_events: int, sample_stride: int = 10) -> Dict:
    from stratachart.sequence_engine import AggTradeEvent
    router = router_factory()
    lat_ns: List[int] = []
    t_start = time.perf_counter_ns()
    base_ts = 1_760_000_000_000
    for i in range(n_events):
        ev = AggTradeEvent(
            symbol="BTCUSDT",
            agg_trade_id=i + 1,
            first_trade_id=i + 1,
            last_trade_id=i + 1,
            price=95000.0 + (i % 50) * 0.5,
            quantity=0.05,
            trade_time_ms=base_ts + i * 100,
            event_time_ms=base_ts + i * 100 + 2,
            is_buyer_maker=(i % 2 == 0),
            generation=0,
        )
        if i % sample_stride == 0:
            t0 = time.perf_counter_ns()
            router.ingest_agg_trade(ev)
            lat_ns.append(time.perf_counter_ns() - t0)
        else:
            router.ingest_agg_trade(ev)
    elapsed_s = (time.perf_counter_ns() - t_start) / 1e9
    stats = percentile_summary_us(lat_ns)
    stats.update({
        "n_events": n_events,
        "elapsed_s": round(elapsed_s, 4),
        "events_per_sec": round(n_events / max(elapsed_s, 1e-9), 1),
        "sample_stride": sample_stride,
    })
    return stats
