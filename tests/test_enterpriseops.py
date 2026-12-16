import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.database import get_db
from app.main import app
from app.models import Base


@pytest.fixture()
def client(tmp_path, monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    Base.metadata.create_all(bind=engine)

    monkeypatch.setattr("app.main.kb.client", __import__("chromadb").EphemeralClient())
    monkeypatch.setattr(
        "app.main.kb.collection",
        app.main.kb.client.get_or_create_collection("test_col"),
    )
    monkeypatch.setattr("app.main.audit.log_path", tmp_path / "audit.jsonl")

    def _override_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def test_unauthorized_request_rejected(client: TestClient):
    resp = client.get("/kb/search", params={"q": "SLA"})
    assert resp.status_code == 401


def test_ingest_and_grounded_search(client: TestClient):
    headers = {"Authorization": "Bearer tok-analyst-001"}
    ingest_resp = client.post(
        "/kb/documents",
        headers=headers,
        json={"doc_id": "sla-doc", "text": "High priority leads get contacted within 15 minutes.", "category": "sop"},
    )
    assert ingest_resp.status_code == 200
    assert ingest_resp.json()["chunks_indexed"] >= 1

    search_resp = client.get("/kb/search", headers=headers, params={"q": "contacted within 15 minutes"})
    assert search_resp.status_code == 200
    assert search_resp.json()["grounded"] is True


def test_approval_workflow_and_self_approval_block(client: TestClient):
    analyst_headers = {"Authorization": "Bearer tok-analyst-001"}
    manager_headers = {"Authorization": "Bearer tok-manager-001"}

    lead_resp = client.post(
        "/leads",
        headers=analyst_headers,
        json={"name": "Sara Al-Hashimi", "area": "Dubai Marina", "budget_aed": 2500000, "priority": "high"},
    )
    assert lead_resp.status_code == 200
    lead_id = lead_resp.json()["id"]

    apr_resp = client.post(
        "/approvals",
        headers=manager_headers,
        json={"lead_id": lead_id, "action_type": "send_email", "proposed_payload": "Hi Sara, sharing Marina listings."},
    )
    assert apr_resp.status_code == 200
    approval_id = apr_resp.json()["approval_id"]

    # Analyst lacks approval rights; requesting manager cannot self-approve.
    denied = client.post(f"/approvals/{approval_id}/approve", headers=analyst_headers)
    assert denied.status_code == 403

    # Same actor cannot approve their own request
    self_approve = client.post(f"/approvals/{approval_id}/approve", headers=manager_headers)
    assert self_approve.status_code == 400

    # Different manager/admin can approve
    admin_headers = {"Authorization": "Bearer tok-admin-001"}
    ok_approve = client.post(f"/approvals/{approval_id}/approve", headers=admin_headers)
    assert ok_approve.status_code == 200
    assert ok_approve.json()["status"] == "approved"
