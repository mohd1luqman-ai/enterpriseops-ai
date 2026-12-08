from contextlib import asynccontextmanager
from datetime import datetime, timezone
from uuid import uuid4
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.auth import Actor, get_current_actor, require_roles
from app.audit import AuditLogger, run_audited
from app.database import get_db, init_db
from app.models import ApprovalTask, LeadRecord
from app.rag import HybridKnowledgeBase

kb = HybridKnowledgeBase()
audit = AuditLogger()


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="EnterpriseOps AI API", version="1.0.0", lifespan=lifespan)


class DocumentIngestRequest(BaseModel):
    doc_id: str = Field(min_length=1, max_length=120)
    text: str = Field(min_length=1)
    category: str = Field(default="sop", max_length=64)


class LeadCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    area: str = Field(min_length=1, max_length=120)
    budget_aed: int = Field(gt=0)
    priority: str = Field(default="high", pattern="^(low|medium|high|vip)$")


class ActionRequestCreate(BaseModel):
    lead_id: int = Field(gt=0)
    action_type: str = Field(pattern="^(send_email|book_viewing)$")
    proposed_payload: str = Field(min_length=1, max_length=2000)


def _route_rep(area: str, budget_aed: int) -> str:
    area_l = area.lower()
    if "marina" in area_l or "downtown" in area_l or budget_aed >= 2_000_000:
        return "Nadia Al-Mansoor"
    if "business bay" in area_l or "hills" in area_l or "jvc" in area_l:
        return "Tariq Haddad"
    return "Leila Darwish"


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/kb/documents")
def ingest_document(
    req: DocumentIngestRequest,
    actor: Actor = Depends(get_current_actor),
    _: None = Depends(lambda actor=Depends(get_current_actor): require_roles(actor, {"analyst", "manager", "admin"})),
):
    return run_audited(
        audit,
        actor_id=actor.actor_id,
        action="api.kb.ingest",
        metadata={"doc_id": req.doc_id, "category": req.category},
        fn=lambda: kb.upsert_document(doc_id=req.doc_id, text=req.text, category=req.category),
    )


@app.get("/kb/search")
def search_kb(
    q: str,
    category: str | None = None,
    top_k: int = 3,
    actor: Actor = Depends(get_current_actor),
):
    if not (1 <= top_k <= 10):
        raise HTTPException(status_code=422, detail="top_k must be between 1 and 10.")
    return run_audited(
        audit,
        actor_id=actor.actor_id,
        action="api.kb.search",
        metadata={"q": q[:100], "category": category, "top_k": top_k},
        fn=lambda: kb.hybrid_search(query=q, top_k=top_k, category=category),
    )


@app.post("/leads")
def create_lead(
    req: LeadCreateRequest,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
):
    def _create():
        rep = _route_rep(req.area, req.budget_aed)
        lead = LeadRecord(
            name=req.name,
            area=req.area,
            budget_aed=req.budget_aed,
            priority=req.priority,
            assigned_rep=rep,
            status="qualified",
        )
        db.add(lead)
        db.commit()
        db.refresh(lead)
        return {"id": lead.id, "name": lead.name, "assigned_rep": lead.assigned_rep, "status": lead.status}

    return run_audited(
        audit,
        actor_id=actor.actor_id,
        action="api.leads.create",
        metadata={"area": req.area, "budget_aed": req.budget_aed, "priority": req.priority},
        fn=_create,
    )


@app.post("/approvals")
def request_approval(
    req: ActionRequestCreate,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
):
    def _stage():
        lead = db.query(LeadRecord).filter(LeadRecord.id == req.lead_id).first()
        if not lead:
            raise HTTPException(status_code=404, detail=f"Lead {req.lead_id} not found.")
        task = ApprovalTask(
            id=f"apr_{uuid4().hex[:8]}",
            lead_id=req.lead_id,
            action_type=req.action_type,
            proposed_payload=req.proposed_payload,
            requested_by=actor.actor_id,
            status="pending",
        )
        db.add(task)
        db.commit()
        db.refresh(task)
        return {"approval_id": task.id, "status": task.status, "requested_by": task.requested_by}

    return run_audited(
        audit,
        actor_id=actor.actor_id,
        action="api.approvals.request",
        metadata={"lead_id": req.lead_id, "action_type": req.action_type},
        fn=_stage,
    )


@app.post("/approvals/{approval_id}/approve")
def approve_action(
    approval_id: str,
    db: Session = Depends(get_db),
    actor: Actor = Depends(get_current_actor),
):
    require_roles(actor, {"manager", "admin"})

    def _approve():
        task = db.query(ApprovalTask).filter(ApprovalTask.id == approval_id).first()
        if not task:
            raise HTTPException(status_code=404, detail=f"Approval '{approval_id}' not found.")
        if task.requested_by == actor.actor_id:
            raise HTTPException(status_code=400, detail="Self-approval is blocked.")
        if task.status != "pending":
            raise HTTPException(status_code=400, detail=f"Approval is already '{task.status}'.")
        task.status = "approved"
        task.approved_by = actor.actor_id
        task.resolved_at = datetime.now(timezone.utc)
        db.commit()
        return {"approval_id": task.id, "status": task.status, "approved_by": task.approved_by}

    return run_audited(
        audit,
        actor_id=actor.actor_id,
        action="api.approvals.approve",
        metadata={"approval_id": approval_id},
        fn=_approve,
    )
