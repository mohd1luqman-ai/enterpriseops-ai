"""Automated verification suite for CareDesk v3.1 (26 tests, unittest/pytest compatible)."""
import json, tempfile, unittest
from pathlib import Path
from pydantic import ValidationError

from caredesk.security import (
    hash_password, verify_password, generate_totp_secret, totp_code, verify_totp,
    create_access_token, verify_access_token, FieldCipher, has_permission,
    can_access_ticket, can_modify_ticket, SlidingWindowLimiter,
)
from caredesk.redaction import redact_phi
from caredesk.sla_engine import evaluate_ticket_sla, compute_business_minutes, parse_utc
from caredesk.rag_engine import HybridRunbookRAG
from caredesk.database import CareDeskDB
from caredesk.schemas import LoginRequest, TicketCreateRequest, TicketPublicResponse


class TestCareDeskV31(unittest.TestCase):
    def test_01_pbkdf2_salted_hash_and_verify(self):
        h1, s1 = hash_password("StrongP@ss123!", iterations=50_000)
        h2, s2 = hash_password("StrongP@ss123!", iterations=50_000)
        self.assertNotEqual(h1, h2)  # random per-user salt
        self.assertTrue(verify_password("StrongP@ss123!", h1, s1, iterations=50_000))
        self.assertFalse(verify_password("WrongPass!", h1, s1, iterations=50_000))

    def test_02_totp_mfa_rfc6238_valid_and_window(self):
        sec = generate_totp_secret()
        code = totp_code(sec, for_time=1766590000)
        self.assertEqual(len(code), 6)
        self.assertTrue(verify_totp(sec, code, for_time=1766590000))
        self.assertTrue(verify_totp(sec, code, for_time=1766590025))  # +-1 step
        self.assertFalse(verify_totp(sec, code, for_time=1766590200))  # expired

    def test_03_jwt_hs256_valid_and_expiry(self):
        tok = create_access_token("USR-001", "end_user", "secret-key-xyz", ttl_sec=900, now=1000)
        pl = verify_access_token(tok, "secret-key-xyz", now=1200)
        self.assertEqual(pl["sub"], "USR-001")
        with self.assertRaises(ValueError):
            verify_access_token(tok, "secret-key-xyz", now=2000)

    def test_04_jwt_rejects_alg_none_and_tampering(self):
        import base64
        h = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').decode().rstrip("=")
        p = base64.urlsafe_b64encode(b'{"sub":"admin","role":"admin","exp":9999999999}').decode().rstrip("=")
        with self.assertRaises(ValueError):
            verify_access_token(f"{h}.{p}.", "secret-key-xyz", now=1000)
        tok = create_access_token("USR-001", "end_user", "secret-key-xyz", now=1000)
        with self.assertRaises(ValueError):
            verify_access_token(tok[:-1] + ("A" if tok[-1] != "A" else "B"), "secret-key-xyz", now=1100)

    def test_05_fernet_field_encryption_roundtrip(self):
        c = FieldCipher()
        ct = c.encrypt("Sensitive clinical note")
        self.assertNotIn("Sensitive", ct)
        self.assertEqual(c.decrypt(ct), "Sensitive clinical note")

    def test_06_rbac_matrix_and_auditor_readonly(self):
        self.assertTrue(has_permission("admin", "anything"))
        self.assertFalse(has_permission("end_user", "audit:read"))
        self.assertTrue(has_permission("auditor", "backup:verify"))
        self.assertFalse(can_modify_ticket("USR-012", "auditor", "USR-001", "USR-007"))

    def test_07_bola_ownership_enforced(self):
        self.assertTrue(can_access_ticket("USR-001", "end_user", "USR-001", "USR-007"))
        self.assertFalse(can_access_ticket("USR-002", "end_user", "USR-001", "USR-007"))
        self.assertTrue(can_access_ticket("USR-009", "tier2_specialist", "USR-001", "USR-007"))

    def test_08_sliding_window_rate_limiter(self):
        lim = SlidingWindowLimiter(max_requests=3, window_sec=60.0)
        self.assertTrue(lim.allow("ip1", now=0.0))
        self.assertTrue(lim.allow("ip1", now=1.0))
        self.assertTrue(lim.allow("ip1", now=2.0))
        self.assertFalse(lim.allow("ip1", now=3.0))
        self.assertTrue(lim.allow("ip1", now=65.0))

    def test_09_phi_redaction_ssn_emirates_mrn_email_phone_ip(self):
        raw = "Patient: Alice Smith SSN 123-45-6789 EID 784-1992-7654321-3 MRN: A123456 DOB: 1992-01-01 mail a@b.com tel +1 555-234-5678 IP 10.1.2.3"
        out, counts = redact_phi(raw)
        for leaked in ["Alice Smith", "123-45-6789", "784-1992-7654321-3", "A123456", "a@b.com", "10.1.2.3"]:
            self.assertNotIn(leaked, out)
        for key in ["SSN", "EMIRATES_ID", "MRN", "DOB", "PATIENT_NAME", "EMAIL", "PHONE", "IPV4"]:
            self.assertGreaterEqual(counts.get(key, 0), 1)

    def test_10_phi_redaction_luhn_credit_card_and_api_key(self):
        raw = "Card 4532 0151 1283 0366 key Bearer abcdefghij1234567890 noncard 1234 5678 9012 3456"
        out, counts = redact_phi(raw)
        self.assertNotIn("4532 0151", out)
        self.assertIn("1234 5678 9012 3456", out)  # fails Luhn -> preserved
        self.assertEqual(counts.get("CREDIT_CARD"), 1)
        self.assertEqual(counts.get("API_KEY"), 1)

    def test_11_sla_p1_24x7_breach_and_escalation(self):
        res = evaluate_ticket_sla("P1", "2026-12-20T00:00:00Z", "2026-12-20T00:25:00Z", "2026-12-20T03:00:00Z")
        self.assertTrue(res["response_breached"])
        self.assertTrue(res["resolution_breached"])
        self.assertEqual(res["escalation_level"], 2)
        self.assertEqual(res["escalation_target"], "it_manager")

    def test_12_sla_p3_pause_window_prevents_false_breach(self):
        res = evaluate_ticket_sla("P3", "2026-12-21T08:00:00Z", "2026-12-21T08:30:00Z", "2026-12-21T16:00:00Z", paused_minutes=60.0)
        self.assertFalse(res["resolution_breached"])
        self.assertEqual(res["resolution_elapsed_min"], 420.0)

    def test_13_sla_business_minutes_skip_weekend(self):
        # Fri 17:00 UTC to Mon 09:00 UTC = 60 min Fri + 60 min Mon = 120 min
        mins = compute_business_minutes(parse_utc("2026-12-18T17:00:00Z"), parse_utc("2026-12-21T09:00:00Z"))
        self.assertEqual(mins, 120.0)

    def test_14_sla_warning_band_80pct(self):
        res = evaluate_ticket_sla("P1", "2026-12-20T00:00:00Z", "2026-12-20T00:13:00Z", "2026-12-20T01:40:00Z")
        self.assertTrue(res["response_warning"])
        self.assertTrue(res["resolution_warning"])
        self.assertFalse(res["resolution_breached"])

    def test_15_hybrid_rag_citations_and_eval(self):
        rbs = [
            {"sop_id": "SOP-A", "title": "PACS DICOM Viewer", "category": "Radiology", "version": "1.0", "approved_by": "Lead", "keywords": "pacs ct mri", "steps": "Restart DICOM cache."},
            {"sop_id": "SOP-B", "title": "Ransomware Isolation", "category": "Security", "version": "2.0", "approved_by": "CISO", "keywords": "malware edr isolate", "steps": "Disconnect network cable."},
        ]
        rag = HybridRunbookRAG(rbs)
        hits = rag.search("CT DICOM viewer black screen", top_k=1)
        self.assertEqual(hits[0]["sop_id"], "SOP-A")
        self.assertIn("SOP-A v1.0", hits[0]["citation"])
        ev = rag.evaluate([("ransomware malware isolate", "SOP-B"), ("pacs mri viewer", "SOP-A")])
        self.assertEqual(ev["hybrid_rrf"]["recall_at_1"], 1.0)

    def test_16_audit_hash_chain_detects_tampering(self):
        with tempfile.TemporaryDirectory() as td:
            db = CareDeskDB(Path(td) / "t.db")
            c = db.connect()
            db.append_audit(c, "u1", "CREATE", "ticket", "T1", {"a": 1})
            db.append_audit(c, "u1", "UPDATE", "ticket", "T1", {"a": 2})
            c.commit()
            self.assertTrue(db.verify_audit_chain(c)[0])
            c.execute("UPDATE audit_log SET detail_json = ? WHERE audit_id = 1", ('{"a":999}',))
            c.commit()
            self.assertFalse(db.verify_audit_chain(c)[0])
            c.close()

    def test_17_backup_restore_drill_integrity_ok(self):
        with tempfile.TemporaryDirectory() as td:
            db = CareDeskDB(Path(td) / "main.db")
            c = db.connect()
            db.append_audit(c, "sys", "INIT", "db", "main", {"ok": True})
            c.commit()
            c.close()
            rep = db.run_backup_and_restore_drill(Path(td) / "bk")
            self.assertEqual(rep["integrity_check"], "ok")
            self.assertTrue(rep["audit_chain_ok"])

    def test_18_sqlite_wal_and_foreign_keys_enabled(self):
        with tempfile.TemporaryDirectory() as td:
            db = CareDeskDB(Path(td) / "wal.db")
            c = db.connect()
            self.assertEqual(c.execute("PRAGMA journal_mode;").fetchone()[0].lower(), "wal")
            self.assertEqual(c.execute("PRAGMA foreign_keys;").fetchone()[0], 1)
            c.close()

    def test_19_pydantic_extra_forbid_blocks_mass_assignment(self):
        with self.assertRaises(ValidationError):
            TicketCreateRequest(department="ICU", category="EHR", priority="P1", title="Test Issue", description="Detailed description here", role="admin")

    def test_20_pydantic_login_totp_strict_6_digits(self):
        with self.assertRaises(ValidationError):
            LoginRequest(username="dr.aminah", password="ValidPassword1!", totp_code="12ab56")

    def test_21_response_model_excludes_secret_fields(self):
        self.assertNotIn("password_hash", TicketPublicResponse.model_fields)
        self.assertNotIn("totp_secret", TicketPublicResponse.model_fields)

    def test_22_seeded_db_record_counts_and_integrity(self):
        dbp = Path("data/caredesk_v31.db")
        self.assertTrue(dbp.is_file())
        db = CareDeskDB(dbp)
        c = db.connect()
        self.assertEqual(c.execute("SELECT COUNT(*) FROM users").fetchone()[0], 12)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM sla_policies").fetchone()[0], 4)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM runbooks").fetchone()[0], 16)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM tickets").fetchone()[0], 120)
        self.assertTrue(db.verify_audit_chain(c)[0])
        c.close()

    def test_23_seeded_tickets_contain_no_raw_seed_phi(self):
        csv_p = Path("data/tickets_120_redacted.csv")
        self.assertTrue(csv_p.is_file())
        txt = csv_p.read_text()
        for raw in ["John Doe", "4455667", "784-1990-1234567-1", "123-45-6789", "10.20.30.40"]:
            self.assertNotIn(raw, txt)

    def test_24_empty_rag_query_safe(self):
        rag = HybridRunbookRAG([{"sop_id": "S1", "title": "Test", "category": "C", "version": "1", "approved_by": "A", "keywords": "x", "steps": "y"}])
        self.assertEqual(len(rag.search("???", top_k=1)), 0)

    def test_25_escalation_ladder_monotonic(self):
        r = evaluate_ticket_sla("P2", "2026-12-20T00:00:00Z", "2026-12-20T00:45:00Z", "2026-12-20T01:00:00Z")
        self.assertTrue(r["response_breached"])
        self.assertFalse(r["resolution_breached"])
        self.assertEqual(r["escalation_level"], 1)

    def test_26_password_dummy_verify_executes(self):
        from caredesk.security import dummy_password_verify
        dummy_password_verify("anything", iterations=10_000)


if __name__ == "__main__":
    unittest.main()
