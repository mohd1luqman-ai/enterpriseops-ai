"""StrataChart v4.3 Layer 3: Inclusive bar counting, aggregation & OHLCV parity check."""
from __future__ import annotations
from typing import Dict, List
import pandas as pd


def expected_inclusive_bar_count(start_open_ms: int, end_open_ms: int, interval_ms: int) -> int:
    """Inclusive bar-count formula: ((end_open_ms - start_open_ms) // interval_ms) + 1."""
    if interval_ms <= 0:
        raise ValueError("interval_ms must be > 0")
    if end_open_ms < start_open_ms:
        raise ValueError("end_open_ms must be >= start_open_ms")
    return ((end_open_ms - start_open_ms) // interval_ms) + 1


def aggregate_trades_to_ohlcv(trades: List[Dict], interval_ms: int = 3_600_000) -> pd.DataFrame:
    """Aggregate aggTrade dicts (trade_time_ms, price, quantity, is_buyer_maker) to OHLCV."""
    if not trades:
        return pd.DataFrame(columns=["open_time_ms", "open", "high", "low", "close", "volume", "quote_volume", "trades", "taker_buy_base"])
    df = pd.DataFrame(trades).sort_values(["trade_time_ms", "agg_trade_id"])
    df["open_time_ms"] = (df["trade_time_ms"] // interval_ms) * interval_ms
    df["quote_val"] = df["price"] * df["quantity"]
    # When buyer is NOT market maker (is_buyer_maker == False), trade is taker-buy
    df["tb_base"] = df["quantity"].where(~df["is_buyer_maker"], 0.0)
    out = df.groupby("open_time_ms", as_index=False).agg(
        open=("price", "first"),
        high=("price", "max"),
        low=("price", "min"),
        close=("price", "last"),
        volume=("quantity", "sum"),
        quote_volume=("quote_val", "sum"),
        trades=("agg_trade_id", "count"),
        taker_buy_base=("tb_base", "sum"),
    )
    return out


def verify_ohlcv_parity(
    computed: pd.DataFrame,
    reference: pd.DataFrame,
    price_tol: float = 1e-8,
    vol_tol: float = 1e-6,
) -> Dict:
    """Independent parity verifier comparing computed bars vs reference REST klines."""
    m = computed.merge(reference, on="open_time_ms", suffixes=("_cmp", "_ref"), how="outer", indicator=True)
    missing_cmp = int((m["_merge"] == "right_only").sum())
    missing_ref = int((m["_merge"] == "left_only").sum())
    both = m[m["_merge"] == "both"]

    mismatches = 0
    max_price_diff = 0.0
    max_vol_diff = 0.0
    ohlc_invariant_violations = 0
    for _, row in both.iterrows():
        p_diffs = [abs(row[f"{c}_cmp"] - row[f"{c}_ref"]) for c in ("open", "high", "low", "close")]
        v_diff = abs(row["volume_cmp"] - row["volume_ref"])
        max_price_diff = max(max_price_diff, max(p_diffs))
        max_vol_diff = max(max_vol_diff, v_diff)
        if max(p_diffs) > price_tol or v_diff > vol_tol:
            mismatches += 1
        if row["low_cmp"] > min(row["open_cmp"], row["close_cmp"]) + price_tol or row["high_cmp"] < max(row["open_cmp"], row["close_cmp"]) - price_tol:
            ohlc_invariant_violations += 1

    parity_ok = (missing_cmp == 0 and missing_ref == 0 and mismatches == 0 and ohlc_invariant_violations == 0)
    return {
        "parity_ok": parity_ok,
        "bars_matched": int(len(both)),
        "missing_in_computed": missing_cmp,
        "missing_in_reference": missing_ref,
        "tolerance_mismatches": mismatches,
        "ohlc_invariant_violations": ohlc_invariant_violations,
        "max_abs_price_diff": float(max_price_diff),
        "max_abs_vol_diff": float(max_vol_diff),
        "price_tol": price_tol,
        "vol_tol": vol_tol,
    }
