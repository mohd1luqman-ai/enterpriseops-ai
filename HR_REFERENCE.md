# EnterpriseOps HR governance reference

A new standalone implementation of the supplied HR architecture, not a recovered copy of the original v3.1 code. The existing CRM/MCP application in app/ is preserved.

```mermaid
flowchart TD
  U[Demo identity] --> API[FastAPI JWT verification]
  API --> RAG[BM25 lexical policy retrieval]
  API --> L[Leave request]
  L -->|Above two days| P[Pending approval]
  P --> M[Line manager only]
  M --> DB[SQLite state and audit]
  L --> DB
```

Run `pip install -r requirements-hr.txt`, configure a persistent randomly generated ENTERPRISEOPS_SECRET locally, then `uvicorn enterpriseops_app:app`. Generate a local demonstration token using `python -c 'from enterpriseops_app import issue_demo_token; print(issue_demo_token("employee-1"))'` with the same configured secret. Run `python -m unittest test_hr_reference -v`. Docker: `docker build -f Dockerfile.hr -t enterpriseops-hr .`.

Implements synthetic employee roles, HS256 token signature and expiry checks, role revalidation, lexical BM25 policy extraction and citation IDs, SQLite leave approval and duplicate/self-approval prevention. No true LLM generation, semantic entailment, MCP execution, line-manager proof token, leave balance, IT or expense operations in this HR reference. Existing app/ has distinct MCP/CRM code. Demo token minting is not an identity provider; no real employee data or internet-facing deployment. No security certification or production claims.
