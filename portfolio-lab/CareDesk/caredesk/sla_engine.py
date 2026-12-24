"""CareDesk v3.1 P1-P4 Independent Response & Resolution SLA Engine with pause/escalation."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional


@dataclass(frozen=True)
class SLAPolicy:
    priority: str
    label: str
    response_minutes: int
    resolution_minutes: int
    warning_ratio: float
    is_24x7: bool
    escalation_ladder: tuple[str, ...]


DEFAULT_POLICIES: Dict[str, SLAPolicy] = {
    "P1": SLAPolicy("P1", "Critical Clinical Outage", 15, 120, 0.80, True, ("tier2_specialist", "it_manager", "on_call_cio")),
    "P2": SLAPolicy("P2", "Major System Degradation", 30, 240, 0.80, True, ("tier2_specialist", "it_manager")),
    "P3": SLAPolicy("P3", "Standard Clinical Support", 120, 1440, 0.80, False, ("tier2_specialist", "it_manager")),
    "P4": SLAPolicy("P4", "Low / Routine Request", 480, 2880, 0.80, False, ("tier1_agent", "it_manager")),
}


def parse_utc(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def compute_business_minutes(start: datetime, end: datetime, work_start_h: int = 8, work_end_h: int = 18) -> float:
    """Elapsed Mon-Fri business minutes between start and end (UTC)."""
    if end <= start:
        return 0.0
    total = 0.0
    cur_day = start.date()
    end_day = end.date()
    while cur_day <= end_day:
        if cur_day.weekday() < 5:
            win_s = datetime(cur_day.year, cur_day.month, cur_day.day, work_start_h, 0, tzinfo=timezone.utc)
            win_e = datetime(cur_day.year, cur_day.month, cur_day.day, work_end_h, 0, tzinfo=timezone.utc)
            lo = max(start, win_s)
            hi = min(end, win_e)
            if hi > lo:
                total += (hi - lo).total_seconds() / 60.0
        cur_day += timedelta(days=1)
    return total


def evaluate_ticket_sla(
    priority: str,
    created_at: str,
    first_response_at: Optional[str],
    resolved_at: Optional[str],
    paused_minutes: float = 0.0,
    now_iso: Optional[str] = None,
) -> Dict:
    pol = DEFAULT_POLICIES[priority]
    t0 = parse_utc(created_at)
    now_dt = parse_utc(now_iso) if now_iso else datetime.now(timezone.utc)
    resp_end = parse_utc(first_response_at) if first_response_at else now_dt
    res_end = parse_utc(resolved_at) if resolved_at else now_dt

    raw_resp_min = (resp_end - t0).total_seconds() / 60.0 if pol.is_24x7 else compute_business_minutes(t0, resp_end)
    raw_res_min = (res_end - t0).total_seconds() / 60.0 if pol.is_24x7 else compute_business_minutes(t0, res_end)
    eff_res_min = max(0.0, raw_res_min - max(0.0, paused_minutes))

    resp_breached = raw_resp_min > pol.response_minutes
    res_breached = eff_res_min > pol.resolution_minutes
    resp_warning = (not resp_breached) and (raw_resp_min >= pol.response_minutes * pol.warning_ratio)
    res_warning = (not res_breached) and (eff_res_min >= pol.resolution_minutes * pol.warning_ratio)

    escalation_level = 0
    escalation_target = None
    if res_breached:
        escalation_level = min(len(pol.escalation_ladder), 2 if priority in ("P1", "P2") else 1)
        escalation_target = pol.escalation_ladder[escalation_level - 1]
    elif resp_breached:
        escalation_level = 1
        escalation_target = pol.escalation_ladder[0]

    return {
        "priority": priority,
        "is_24x7": pol.is_24x7,
        "response_elapsed_min": round(raw_resp_min, 2),
        "response_target_min": pol.response_minutes,
        "response_breached": bool(resp_breached),
        "response_warning": bool(resp_warning),
        "resolution_elapsed_min": round(eff_res_min, 2),
        "resolution_target_min": pol.resolution_minutes,
        "resolution_breached": bool(res_breached),
        "resolution_warning": bool(res_warning),
        "escalation_level": escalation_level,
        "escalation_target": escalation_target,
    }
