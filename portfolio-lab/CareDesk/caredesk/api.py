"""CareDesk 3.2 demo API."""
from __future__ import annotations
import os
import secrets
from typing import List
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from caredesk.database import CareDeskDB
from caredesk.rag_engine import HybridRunbookRAG
from caredesk.redaction import redact_phi
from caredesk.schemas import LoginRequest, RunbookSearchResponse, TicketCreateRequest, TicketPublicResponse
from caredesk.security import (
    SlidingWindowLimiter,
    can_access_ticket,
    dummy_password_verify,
    has_permission,
    verify_access_token,
    verify_password,
    verify_totp,
    create_access_token,
)

ENV = os.getenv("CAREDESK_ENV", "production").lower()
JWT_SECRET = os.getenv("CAREDESK_JWT_SECRET", "")
ALLOWED_ORIGINS = [o.strip() for o in os.getenv("CAREDESK_CORS_ORIGINS", "https://caredesk.local").split(",") if o.strip()]

app = FastAPI(
    title="CareDesk Healthcare IT Service Desk API",
    version="3.2.0",
    docs_url=None if ENV == "production" else "/docs",
    redoc_url=None if ENV == "production" else "/redoc",
    openapi_url=None if ENV == "production" else "/openapi.json",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Authorization", "Content-Type"],
)

DB = CareDeskDB(os.getenv("CAREDESK_DB_PATH", "data/caredesk_v31.db"))
LOGIN_LIMITER = SlidingWindowLimiter(max_requests=10, window_sec=60.0)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Cache-Control"] = "no-store"
    return resp


def get_actor(authorization: str = Header(default="")) -> dict:
    if len(JWT_SECRET) < 32:
        raise HTTPException(status_code=503, detail="Server signing key unconfigured")
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    try:
        return verify_access_token(authorization[7:].strip(), JWT_SECRET)
    except (ValueError, TypeError, AttributeError, KeyError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired credentials")


@app.post("/auth/login")
def login(body: LoginRequest, request: Request):
    if len(JWT_SECRET) < 32:
        raise HTTPException(status_code=503, detail="Server signing key unconfigured")
    client_ip = request.client.host if request.client else "unknown"
    if not LOGIN_LIMITER.allow(f"{client_ip}:{body.username}"):
        raise HTTPException(status_code=429, detail="Too many login attempts")
    conn = DB.connect()
    try:
        user = conn.execute("SELECT * FROM users WHERE username = ? AND active = 1", (body.username,)).fetchone()
        if not user:
            dummy_password_verify(body.password)
            raise HTTPException(status_code=401, detail="Invalid credentials")
        pw_ok = verify_password(body.password, user["password_hash"], user["password_salt"])
        mfa_ok = (not user["mfa_enabled"]) or verify_totp(user["totp_secret"], body.totp_code)
        if not (pw_ok and mfa_ok):
            DB.append_audit(conn, user["user_id"], "LOGIN_DENIED", "user", user["user_id"], {"ip": client_ip})
            conn.commit()
            raise HTTPException(status_code=401, detail="Invalid credentials")
        token = create_access_token(user["user_id"], user["role"], JWT_SECRET)
        DB.append_audit(conn, user["user_id"], "LOGIN_SUCCESS", "user", user["user_id"], {"ip": client_ip})
        conn.commit()
        return {"access_token": token, "token_type": "bearer", "expires_in": 900}
    finally:
        conn.close()


@app.get("/tickets/{ticket_id}", response_model=TicketPublicResponse)
def get_ticket(ticket_id: str, actor: dict = Depends(get_actor)):
    conn = DB.connect()
    try:
        row = conn.execute("SELECT * FROM tickets WHERE ticket_id = ?", (ticket_id,)).fetchone()
        if not row or not can_access_ticket(actor["sub"], actor["role"], row["requester_id"], row["assignee_id"]):
            raise HTTPException(status_code=404, detail="Ticket not found")
        import json
        return TicketPublicResponse(
            ticket_id=row["ticket_id"],
            department=row["department"],
            category=row["category"],
            priority=row["priority"],
            status=row["status"],
            title_redacted=row["title_redacted"],
            description_redacted=row["description_redacted"],
            phi_redaction_counts=json.loads(row["phi_redaction_counts_json"]),
            matched_sop_id=row["matched_sop_id"],
            fcr_resolved=bool(row["fcr_resolved"]),
            escalation_level=row["escalation_level"],
            escalation_target=row["escalation_target"],
            response_breached=bool(row["response_breached"]),
            resolution_breached=bool(row["resolution_breached"]),
            created_at=row["created_at"],
            resolved_at=row["resolved_at"],
        )
    finally:
        conn.close()


@app.get("/runbooks/search", response_model=List[RunbookSearchResponse])
def search_runbooks(q: str = Query(min_length=2, max_length=200), top_k: int = Query(default=3, ge=1, le=10), actor: dict = Depends(get_actor)):
    if not has_permission(actor["role"], "runbook:read"):
        raise HTTPException(status_code=403, detail="Forbidden")
    conn = DB.connect()
    try:
        rbs = [dict(r) for r in conn.execute("SELECT * FROM runbooks").fetchall()]
    finally:
        conn.close()
    rag = HybridRunbookRAG(rbs)
    return [RunbookSearchResponse(**{k: h[k] for k in RunbookSearchResponse.model_fields}) for h in rag.search(q, top_k=top_k)]
