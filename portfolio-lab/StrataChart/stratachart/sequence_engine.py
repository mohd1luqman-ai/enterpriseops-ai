"""StrataChart v4.3 Layer 1: Multi-symbol sequence-domain isolation & atomic handoff."""
from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Tuple


class StreamDomain(str, Enum):
    AGG_TRADE = "aggTrade"
    KLINE = "kline"


class IngestStatus(str, Enum):
    ACCEPTED = "accepted"
    DUPLICATE_DROPPED = "duplicate_dropped"
    STALE_GENERATION = "stale_generation"
    GAP_HELD = "gap_held"
    BUFFERED = "buffered"
    INVALID = "invalid"


@dataclass(frozen=True)
class AggTradeEvent:
    symbol: str
    agg_trade_id: int       # Binance 'a'
    first_trade_id: int     # Binance 'f'
    last_trade_id: int      # Binance 'l'
    price: float            # Binance 'p'
    quantity: float         # Binance 'q'
    trade_time_ms: int      # Binance 'T'
    event_time_ms: int      # Binance 'E'
    is_buyer_maker: bool    # Binance 'm'
    generation: int = 0

    def validate(self) -> Optional[str]:
        if not self.symbol or self.symbol != self.symbol.upper():
            return "symbol must be non-empty uppercase"
        if self.agg_trade_id < 0 or self.first_trade_id < 0 or self.last_trade_id < self.first_trade_id:
            return "invalid trade ID ordering"
        if not (self.price > 0 and self.quantity >= 0):
            return "price must be > 0 and quantity >= 0"
        if self.trade_time_ms <= 0 or self.event_time_ms <= 0:
            return "timestamps must be positive epoch ms"
        return None


@dataclass(frozen=True)
class KlineEvent:
    symbol: str
    interval: str           # Binance 'k.i'
    open_time_ms: int       # Binance 'k.t'
    close_time_ms: int      # Binance 'k.T'
    first_trade_id: int     # Binance 'k.f'
    last_trade_id: int      # Binance 'k.L'
    open: float
    high: float
    low: float
    close: float
    volume: float
    quote_volume: float
    trades: int
    taker_buy_base: float
    taker_buy_quote: float
    is_closed: bool         # Binance 'k.x'
    event_time_ms: int      # Binance 'E'
    generation: int = 0

    def validate(self) -> Optional[str]:
        if not self.symbol or self.symbol != self.symbol.upper():
            return "symbol must be uppercase"
        if self.close_time_ms < self.open_time_ms:
            return "close_time_ms < open_time_ms"
        if self.low <= 0 or self.high < max(self.open, self.close) or self.low > min(self.open, self.close):
            return "OHLC invariant violated"
        if self.volume < 0 or self.taker_buy_base < 0 or self.taker_buy_base > self.volume + 1e-12:
            return "volume invariant violated"
        if self.trades < 0:
            return "negative trade count"
        return None


@dataclass
class DomainWatermark:
    committed_id: Optional[int] = None
    held: bool = False
    gap_expected_from: Optional[int] = None
    gap_observed_to: Optional[int] = None
    last_trade_id: Optional[int] = None
    last_event_ts_ms: Optional[int] = None
    accepted: int = 0
    duplicates: int = 0
    gaps_detected: int = 0
    stale_dropped: int = 0
    invalid_dropped: int = 0


@dataclass
class SymbolPipelineState:
    symbol: str
    generation: int = 0
    bootstrapping: bool = False
    domains: Dict[Tuple[str, str], DomainWatermark] = field(default_factory=dict)
    ws_buffer: List[AggTradeEvent] = field(default_factory=list)
    max_buffer_size: int = 50000
    accepted_agg_trades: List[AggTradeEvent] = field(default_factory=list)
    accepted_klines: Dict[Tuple[str, int], KlineEvent] = field(default_factory=dict)

    def get_wm(self, domain: StreamDomain, key: str = "default") -> DomainWatermark:
        dk = (domain.value, key)
        if dk not in self.domains:
            self.domains[dk] = DomainWatermark()
        return self.domains[dk]


class SequenceDomainRouter:
    """Routes multi-symbol aggTrade & kline streams with strict domain isolation."""

    def __init__(self, symbols: Tuple[str, ...] = ("BTCUSDT", "ETHUSDT", "SOLUSDT"), keep_history: bool = True):
        self.states: Dict[str, SymbolPipelineState] = {s: SymbolPipelineState(symbol=s) for s in symbols}
        self.keep_history = keep_history
        self.audit_events: List[Dict] = []

    def _state(self, symbol: str) -> SymbolPipelineState:
        if symbol not in self.states:
            self.states[symbol] = SymbolPipelineState(symbol=symbol)
        return self.states[symbol]

    def bump_generation(self, symbol: str, reason: str = "ws_reconnect") -> int:
        st = self._state(symbol)
        st.generation += 1
        self.audit_events.append({"symbol": symbol, "event": "generation_bump", "generation": st.generation, "reason": reason})
        return st.generation

    def begin_bootstrap(self, symbol: str) -> None:
        st = self._state(symbol)
        st.bootstrapping = True
        st.ws_buffer.clear()

    def ingest_agg_trade(self, ev: AggTradeEvent) -> IngestStatus:
        st = self._state(ev.symbol)
        wm = st.get_wm(StreamDomain.AGG_TRADE)
        if ev.generation < st.generation:
            wm.stale_dropped += 1
            return IngestStatus.STALE_GENERATION
        err = ev.validate()
        if err is not None:
            wm.invalid_dropped += 1
            return IngestStatus.INVALID
        if st.bootstrapping:
            if len(st.ws_buffer) >= st.max_buffer_size:
                # Overflow forces watermark hold until re-bootstrap
                wm.held = True
                return IngestStatus.GAP_HELD
            st.ws_buffer.append(ev)
            return IngestStatus.BUFFERED
        return self._apply_agg_trade(st, wm, ev)

    def _apply_agg_trade(self, st: SymbolPipelineState, wm: DomainWatermark, ev: AggTradeEvent) -> IngestStatus:
        if wm.committed_id is not None:
            if ev.agg_trade_id <= wm.committed_id:
                wm.duplicates += 1
                return IngestStatus.DUPLICATE_DROPPED
            if ev.agg_trade_id > wm.committed_id + 1:
                wm.held = True
                wm.gaps_detected += 1
                wm.gap_expected_from = wm.committed_id + 1
                wm.gap_observed_to = ev.agg_trade_id - 1
                self.audit_events.append({
                    "symbol": st.symbol, "domain": StreamDomain.AGG_TRADE.value,
                    "event": "gap_detected", "expected_from": wm.gap_expected_from,
                    "observed_id": ev.agg_trade_id,
                })
                return IngestStatus.GAP_HELD
            if wm.held:
                # Do not advance past held watermark outside explicit atomic recovery
                return IngestStatus.GAP_HELD
        wm.committed_id = ev.agg_trade_id
        wm.last_trade_id = ev.last_trade_id
        wm.last_event_ts_ms = ev.trade_time_ms
        wm.accepted += 1
        if self.keep_history:
            st.accepted_agg_trades.append(ev)
        return IngestStatus.ACCEPTED

    def commit_rest_bootstrap(self, symbol: str, rest_snapshot: List[AggTradeEvent]) -> Dict:
        """Atomically commit REST backfill + buffered WS events; hold watermark on any gap."""
        st = self._state(symbol)
        wm = st.get_wm(StreamDomain.AGG_TRADE)
        if not rest_snapshot:
            st.bootstrapping = False
            wm.held = True
            return {"status": "failed_empty_snapshot", "held": True, "committed_id": wm.committed_id}

        # Validate & sort REST snapshot strictly by agg_trade_id
        ordered_rest = sorted(rest_snapshot, key=lambda e: e.agg_trade_id)
        dedup_rest: List[AggTradeEvent] = []
        seen = set()
        for e in ordered_rest:
            if e.validate() is not None:
                st.bootstrapping = False
                wm.held = True
                return {"status": "failed_invalid_snapshot", "held": True, "committed_id": wm.committed_id}
            if e.agg_trade_id not in seen:
                seen.add(e.agg_trade_id)
                dedup_rest.append(e)

        # Ensure internal contiguity of REST backfill
        for i in range(1, len(dedup_rest)):
            if dedup_rest[i].agg_trade_id != dedup_rest[i - 1].agg_trade_id + 1:
                st.bootstrapping = False
                wm.held = True
                wm.gap_expected_from = dedup_rest[i - 1].agg_trade_id + 1
                wm.gap_observed_to = dedup_rest[i].agg_trade_id - 1
                return {"status": "failed_internal_gap", "held": True, "committed_id": wm.committed_id}

        # Check splice against existing committed watermark if resuming from a gap
        if wm.committed_id is not None and dedup_rest[0].agg_trade_id > wm.committed_id + 1:
            st.bootstrapping = False
            wm.held = True
            return {"status": "failed_left_gap", "held": True, "committed_id": wm.committed_id}

        # Filter buffered WS events strictly belonging to current generation
        live_buf = sorted(
            [e for e in st.ws_buffer if e.generation == st.generation and e.validate() is None],
            key=lambda e: e.agg_trade_id,
        )
        # Ensure snapshot overlaps or directly precedes first post-snapshot WS event
        snap_last = dedup_rest[-1].agg_trade_id
        post_events = [e for e in live_buf if e.agg_trade_id > snap_last]
        if post_events and post_events[0].agg_trade_id > snap_last + 1:
            st.bootstrapping = False
            wm.held = True
            wm.gap_expected_from = snap_last + 1
            wm.gap_observed_to = post_events[0].agg_trade_id - 1
            return {"status": "failed_splice_gap", "held": True, "committed_id": wm.committed_id}

        # Verify contiguity inside post_events (deduping duplicates)
        clean_post: List[AggTradeEvent] = []
        last_id = snap_last
        for e in post_events:
            if e.agg_trade_id <= last_id:
                wm.duplicates += 1
                continue
            if e.agg_trade_id > last_id + 1:
                st.bootstrapping = False
                wm.held = True
                wm.gap_expected_from = last_id + 1
                wm.gap_observed_to = e.agg_trade_id - 1
                return {"status": "failed_buffer_gap", "held": True, "committed_id": wm.committed_id}
            clean_post.append(e)
            last_id = e.agg_trade_id

        # Atomic commit
        rest_applied = 0
        for e in dedup_rest:
            if wm.committed_id is None or e.agg_trade_id > wm.committed_id:
                wm.committed_id = e.agg_trade_id
                wm.last_trade_id = e.last_trade_id
                wm.last_event_ts_ms = e.trade_time_ms
                wm.accepted += 1
                rest_applied += 1
                if self.keep_history:
                    st.accepted_agg_trades.append(e)
            else:
                wm.duplicates += 1

        buf_applied = 0
        for e in clean_post:
            wm.committed_id = e.agg_trade_id
            wm.last_trade_id = e.last_trade_id
            wm.last_event_ts_ms = e.trade_time_ms
            wm.accepted += 1
            buf_applied += 1
            if self.keep_history:
                st.accepted_agg_trades.append(e)

        wm.held = False
        wm.gap_expected_from = None
        wm.gap_observed_to = None
        st.bootstrapping = False
        st.ws_buffer.clear()
        self.audit_events.append({
            "symbol": symbol, "event": "atomic_handoff_commit",
            "rest_applied": rest_applied, "buffer_applied": buf_applied,
            "committed_id": wm.committed_id,
        })
        return {
            "status": "committed", "held": False,
            "rest_applied": rest_applied, "buffer_applied": buf_applied,
            "committed_id": wm.committed_id,
        }

    def ingest_kline(self, ev: KlineEvent) -> IngestStatus:
        """Isolated sequence domain for kline updates (never collides with aggTrade 'a')."""
        st = self._state(ev.symbol)
        wm = st.get_wm(StreamDomain.KLINE, key=ev.interval)
        if ev.generation < st.generation:
            wm.stale_dropped += 1
            return IngestStatus.STALE_GENERATION
        if ev.validate() is not None:
            wm.invalid_dropped += 1
            return IngestStatus.INVALID
        if wm.committed_id is not None and ev.open_time_ms < wm.committed_id:
            wm.duplicates += 1
            return IngestStatus.DUPLICATE_DROPPED
        if ev.is_closed:
            if wm.committed_id is None or ev.open_time_ms >= wm.committed_id:
                wm.committed_id = ev.open_time_ms
                wm.last_trade_id = ev.last_trade_id
                wm.last_event_ts_ms = ev.close_time_ms
        wm.accepted += 1
        if self.keep_history:
            st.accepted_klines[(ev.interval, ev.open_time_ms)] = ev
        return IngestStatus.ACCEPTED
