"""Local synthetic dashboard."""
from __future__ import annotations
import json
import sqlite3
from pathlib import Path
import pandas as pd
import streamlit as st

st.set_page_config(page_title="CareDesk v3.2 — Healthcare IT Service Desk", layout="wide")
DB_PATH = Path("data/caredesk_v31.db")


def _card(title: str, caption: str = ""):
    box = st.container(border=True)
    box.subheader(title)
    if caption:
        box.caption(caption)
    return box


st.title("CareDesk v3.2 — Healthcare IT Service Desk")
if not DB_PATH.exists():
    st.error("Database data/caredesk_v31.db not found. Run seed builder first.")
    st.stop()

conn = sqlite3.connect(str(DB_PATH))
tickets = pd.read_sql_query("SELECT ticket_id, department, priority, status, matched_sop_id, response_breached, resolution_breached, escalation_target, resolved_at, fcr_resolved, escalation_level FROM tickets", conn)
conn.close()

resolved = tickets[tickets["resolved_at"].notna()].copy()
c1, c2, c3, c4 = st.columns(4)
with c1:
    with _card("Total Tickets", "60-day clinical window"):
        st.metric("Tickets", len(tickets))
with c2:
    with _card("Resolution SLA", "Resolved or closed only"):
        st.metric("Compliance", f"{(1 - resolved['resolution_breached'].mean()) * 100:.1f}%")
with c3:
    with _card("FCR Rate", "First-contact resolved"):
        st.metric("FCR", f"{resolved['fcr_resolved'].mean() * 100:.1f}%" if len(resolved) else "N/A")
with c4:
    with _card("Escalations", "Auto-escalated breaches"):
        st.metric("Escalated", int((tickets["escalation_level"] > 0).sum()))

st.dataframe(tickets[["ticket_id", "department", "priority", "status", "matched_sop_id", "response_breached", "resolution_breached", "escalation_target"]], use_container_width=True)
