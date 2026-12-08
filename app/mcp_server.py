import json
from fastmcp import FastMCP
from app.audit import AuditLogger, run_audited
from app.database import SessionLocal
from app.models import LeadRecord
from app.rag import HybridKnowledgeBase

mcp = FastMCP("EnterpriseOpsMCP")
kb = HybridKnowledgeBase()
audit = AuditLogger()


@mcp.tool()
def kb_search(query: str, category: str | None = None, top_k: int = 3, actor_id: str = "mcp_client") -> str:
    """Search company SOPs and policies with hybrid scoring and source citations."""
    res = run_audited(
        audit,
        actor_id=actor_id,
        action="mcp.kb_search",
        metadata={"query": query[:100], "category": category, "top_k": top_k},
        fn=lambda: kb.hybrid_search(query=query, top_k=top_k, category=category),
    )
    return json.dumps(res, indent=2)


@mcp.tool()
def kb_list_documents(actor_id: str = "mcp_client") -> str:
    """List indexed documents and chunk counts in the EnterpriseOps knowledge base."""
    res = run_audited(audit, actor_id=actor_id, action="mcp.kb_list_documents", metadata={}, fn=kb.list_documents)
    return json.dumps(res, indent=2)


@mcp.tool()
def crm_list_high_priority_leads(limit: int = 10, actor_id: str = "mcp_client") -> str:
    """List high-priority CRM leads from the operational database."""
    def _query():
        with SessionLocal() as db:
            rows = (
                db.query(LeadRecord)
                .filter(LeadRecord.priority == "high")
                .order_by(LeadRecord.id.desc())
                .limit(limit)
                .all()
            )
            return [
                {
                    "id": r.id,
                    "name": r.name,
                    "area": r.area,
                    "budget_aed": r.budget_aed,
                    "assigned_rep": r.assigned_rep,
                    "status": r.status,
                }
                for r in rows
            ]

    res = run_audited(
        audit,
        actor_id=actor_id,
        action="mcp.crm_list_high_priority_leads",
        metadata={"limit": limit},
        fn=_query,
    )
    return json.dumps(res, indent=2)


if __name__ == "__main__":
    mcp.run()
