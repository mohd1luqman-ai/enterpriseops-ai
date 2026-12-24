"""CareDesk v3.1 SQLite WAL Engine, Hash-Chained Audit Log, Online Backup & Integrity Drill."""
from __future__ import annotations
import hashlib
import json
import sqlite3
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY,
    username TEXT UNIQUE NOT NULL,
    full_name TEXT NOT NULL,
    department TEXT NOT NULL,
    role TEXT NOT NULL,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    password_salt TEXT NOT NULL,
    totp_secret TEXT NOT NULL,
    mfa_enabled INTEGER NOT NULL DEFAULT 1,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS refresh_tokens (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(user_id),
    expires_at TEXT NOT NULL,
    revoked INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sla_policies (
    priority TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    response_minutes INTEGER NOT NULL,
    resolution_minutes INTEGER NOT NULL,
    warning_ratio REAL NOT NULL,
    is_24x7 INTEGER NOT NULL,
    escalation_ladder_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runbooks (
    sop_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    version TEXT NOT NULL,
    approved_by TEXT NOT NULL,
    keywords TEXT NOT NULL,
    steps TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tickets (
    ticket_id TEXT PRIMARY KEY,
    requester_id TEXT NOT NULL REFERENCES users(user_id),
    assignee_id TEXT REFERENCES users(user_id),
    department TEXT NOT NULL,
    category TEXT NOT NULL,
    priority TEXT NOT NULL REFERENCES sla_policies(priority),
    status TEXT NOT NULL,
    title_redacted TEXT NOT NULL,
    description_redacted TEXT NOT NULL,
    description_encrypted TEXT,
    phi_redaction_counts_json TEXT NOT NULL,
    matched_sop_id TEXT REFERENCES runbooks(sop_id),
    fcr_resolved INTEGER NOT NULL DEFAULT 0,
    paused_minutes REAL NOT NULL DEFAULT 0.0,
    escalation_level INTEGER NOT NULL DEFAULT 0,
    escalation_target TEXT,
    created_at TEXT NOT NULL,
    first_response_at TEXT,
    resolved_at TEXT,
    response_breached INTEGER NOT NULL DEFAULT 0,
    resolution_breached INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS ticket_comments (
    comment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id TEXT NOT NULL REFERENCES tickets(ticket_id),
    author_id TEXT NOT NULL REFERENCES users(user_id),
    body_redacted TEXT NOT NULL,
    is_internal INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_utc TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    detail_json TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    entry_hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS backup_drills (
    drill_id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_utc TEXT NOT NULL,
    backup_path TEXT NOT NULL,
    integrity_check TEXT NOT NULL,
    audit_chain_ok INTEGER NOT NULL,
    ticket_count INTEGER NOT NULL,
    rto_ms REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_tickets_status_prio ON tickets(status, priority);
CREATE INDEX IF NOT EXISTS idx_tickets_dept ON tickets(department);
CREATE INDEX IF NOT EXISTS idx_tickets_req ON tickets(requester_id);
CREATE INDEX IF NOT EXISTS idx_audit_entity ON audit_log(entity_type, entity_id);
"""


def _compute_audit_hash(prev_hash: str, ts_utc: str, actor_id: str, action: str, entity_type: str, entity_id: str, detail_json: str) -> str:
    payload = f"{prev_hash}|{ts_utc}|{actor_id}|{action}|{entity_type}|{entity_id}|{detail_json}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class CareDeskDB:
    """Thread-safe single-writer SQLite WAL wrapper with tamper-evident audit chain."""

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._write_lock = threading.RLock()
        self.init_schema()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=5.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.execute("PRAGMA busy_timeout=5000;")
        conn.execute("PRAGMA wal_autocheckpoint=1000;")
        return conn

    def init_schema(self) -> None:
        with self._write_lock:
            conn = self.connect()
            try:
                conn.executescript(SCHEMA_SQL)
                conn.commit()
            finally:
                conn.close()

    def append_audit(self, conn: sqlite3.Connection, actor_id: str, action: str, entity_type: str, entity_id: str, detail: Dict, ts_utc: Optional[str] = None) -> str:
        ts = ts_utc or datetime.now(timezone.utc).isoformat()
        detail_json = json.dumps(detail, sort_keys=True, separators=(",", ":"))
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT entry_hash FROM audit_log ORDER BY audit_id DESC LIMIT 1").fetchone()
        prev_hash = row["entry_hash"] if row else "0" * 64
        eh = _compute_audit_hash(prev_hash, ts, actor_id, action, entity_type, entity_id, detail_json)
        conn.execute(
            "INSERT INTO audit_log (ts_utc, actor_id, action, entity_type, entity_id, detail_json, prev_hash, entry_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (ts, actor_id, action, entity_type, entity_id, detail_json, prev_hash, eh),
        )
        return eh

    def verify_audit_chain(self, conn: Optional[sqlite3.Connection] = None) -> tuple[bool, int]:
        own = conn is None
        c = self.connect() if own else conn
        try:
            rows = c.execute("SELECT * FROM audit_log ORDER BY audit_id ASC").fetchall()
            prev = "0" * 64
            for r in rows:
                expected = _compute_audit_hash(prev, r["ts_utc"], r["actor_id"], r["action"], r["entity_type"], r["entity_id"], r["detail_json"])
                if r["prev_hash"] != prev or r["entry_hash"] != expected:
                    return False, len(rows)
                prev = r["entry_hash"]
            return True, len(rows)
        finally:
            if own:
                c.close()

    def run_backup_and_restore_drill(self, backup_dir: str | Path) -> Dict:
        """Online SQLite Backup API snapshot + WAL truncate + staging restore integrity verification."""
        bdir = Path(backup_dir)
        bdir.mkdir(parents=True, exist_ok=True)
        ts_slug = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        bpath = bdir / f"caredesk_backup_{ts_slug}.db"
        t0 = time.perf_counter_ns()
        with self._write_lock:
            src = self.connect()
            dst = sqlite3.connect(str(bpath))
            try:
                src.backup(dst)
                src.execute("PRAGMA wal_checkpoint(TRUNCATE);")
            finally:
                dst.close()
                src.close()

        # Restore drill into temp file and verify integrity + hash chain + row sanity
        with tempfile.TemporaryDirectory() as td:
            restore_path = Path(td) / "restored.db"
            b_conn = sqlite3.connect(str(bpath))
            r_conn = sqlite3.connect(str(restore_path))
            r_conn.row_factory = sqlite3.Row
            try:
                b_conn.backup(r_conn)
                integ = r_conn.execute("PRAGMA integrity_check;").fetchone()[0]
                t_count = int(r_conn.execute("SELECT COUNT(*) FROM tickets;").fetchone()[0])
                chain_ok, audit_count = self.verify_audit_chain(r_conn)
            finally:
                r_conn.close()
                b_conn.close()

        rto_ms = (time.perf_counter_ns() - t0) / 1e6
        drill = {
            "ts_utc": datetime.now(timezone.utc).isoformat(),
            "backup_path": bpath.name,
            "integrity_check": integ,
            "audit_chain_ok": bool(chain_ok),
            "audit_entries_verified": audit_count,
            "ticket_count": t_count,
            "rto_ms": round(rto_ms, 2),
        }
        with self._write_lock:
            conn = self.connect()
            try:
                conn.execute(
                    "INSERT INTO backup_drills (ts_utc, backup_path, integrity_check, audit_chain_ok, ticket_count, rto_ms) VALUES (?, ?, ?, ?, ?, ?)",
                    (drill["ts_utc"], drill["backup_path"], integ, int(chain_ok), t_count, drill["rto_ms"]),
                )
                self.append_audit(conn, "system", "BACKUP_RESTORE_DRILL", "database", bpath.name, drill)
                conn.commit()
            finally:
                conn.close()
        return drill
