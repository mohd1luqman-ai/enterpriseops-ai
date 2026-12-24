"""CareDesk v3.1 Pydantic v2 strict input & explicit response allowlist schemas."""
from __future__ import annotations
from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field

Priority = Literal["P1", "P2", "P3", "P4"]
TicketStatus = Literal["open", "in_progress", "waiting_user", "waiting_vendor", "escalated", "resolved", "closed"]
UserRole = Literal["end_user", "tier1_agent", "tier2_specialist", "it_manager", "admin", "auditor"]


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=8, max_length=128)
    totp_code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class TicketCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    department: str = Field(min_length=2, max_length=64)
    category: str = Field(min_length=2, max_length=64)
    priority: Priority
    title: str = Field(min_length=4, max_length=160)
    description: str = Field(min_length=10, max_length=4000)


class TicketPublicResponse(BaseModel):
    """Explicit response allowlist (never exposes password_hash, salt, or totp_secret)."""
    model_config = ConfigDict(extra="forbid")
    ticket_id: str
    department: str
    category: str
    priority: Priority
    status: TicketStatus
    title_redacted: str
    description_redacted: str
    phi_redaction_counts: Dict[str, int]
    matched_sop_id: Optional[str] = None
    fcr_resolved: bool
    escalation_level: int
    escalation_target: Optional[str] = None
    response_breached: bool
    resolution_breached: bool
    created_at: str
    resolved_at: Optional[str] = None


class UserPublicResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: str
    username: str
    full_name: str
    department: str
    role: UserRole
    mfa_enabled: bool
    active: bool


class RunbookSearchResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sop_id: str
    title: str
    version: str
    category: str
    approved_by: str
    score: float
    citation: str
    snippet: str
