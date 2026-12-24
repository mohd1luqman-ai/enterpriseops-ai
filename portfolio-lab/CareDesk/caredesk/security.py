"""CareDesk v3.1 Security: PBKDF2-600k, RFC 6238 TOTP MFA, pinned HS256 JWT, Fernet ePHI, RBAC/BOLA, rate limit."""
from __future__ import annotations
import base64
import hashlib
import hmac
import json
import secrets
import struct
import threading
import time
from collections import deque
from typing import Dict, Optional, Set
from cryptography.fernet import Fernet

PBKDF2_ITERATIONS = 600_000  # OWASP-aligned PBKDF2-HMAC-SHA256 work factor
ACCESS_TOKEN_TTL_SEC = 900   # 15 minutes
REFRESH_TOKEN_TTL_SEC = 86_400 * 7  # 7 days

# Explicit role-permission matrix
ROLE_PERMISSIONS: Dict[str, Set[str]] = {
    "end_user": {"ticket:create", "ticket:read_own", "ticket:comment_own", "runbook:read"},
    "tier1_agent": {"ticket:create", "ticket:read_all", "ticket:update_assigned", "ticket:comment_all", "runbook:read"},
    "tier2_specialist": {"ticket:create", "ticket:read_all", "ticket:update_all", "ticket:comment_all", "ticket:escalate", "runbook:read", "analytics:read"},
    "it_manager": {"ticket:create", "ticket:read_all", "ticket:update_all", "ticket:comment_all", "ticket:escalate", "runbook:read", "runbook:write", "analytics:read", "audit:read"},
    "admin": {"*"},
    "auditor": {"ticket:read_all", "runbook:read", "analytics:read", "audit:read", "backup:verify"},
}


def has_permission(role: str, perm: str) -> bool:
    perms = ROLE_PERMISSIONS.get(role, set())
    return "*" in perms or perm in perms


def can_access_ticket(actor_user_id: str, actor_role: str, ticket_requester_id: str, ticket_assignee_id: Optional[str]) -> bool:
    """BOLA guard: object-level authorization check executed on every ticket lookup/mutation."""
    if actor_role in {"admin", "it_manager", "tier2_specialist", "tier1_agent", "auditor"}:
        return True
    return actor_user_id == ticket_requester_id or (ticket_assignee_id is not None and actor_user_id == ticket_assignee_id)


def can_modify_ticket(actor_user_id: str, actor_role: str, ticket_requester_id: str, ticket_assignee_id: Optional[str]) -> bool:
    if actor_role in {"admin", "it_manager", "tier2_specialist"}:
        return True
    if actor_role == "tier1_agent":
        return ticket_assignee_id in (None, actor_user_id)
    if actor_role == "end_user":
        return actor_user_id == ticket_requester_id
    return False  # auditors are strictly read-only


def hash_password(password: str, salt: Optional[bytes] = None, iterations: int = PBKDF2_ITERATIONS) -> tuple[str, str]:
    salt_b = salt if salt is not None else secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_b, iterations)
    return base64.b64encode(dk).decode("ascii"), base64.b64encode(salt_b).decode("ascii")


def verify_password(password: str, stored_hash_b64: str, stored_salt_b64: str, iterations: int = PBKDF2_ITERATIONS) -> bool:
    salt_b = base64.b64decode(stored_salt_b64.encode("ascii"))
    cand_b64, _ = hash_password(password, salt=salt_b, iterations=iterations)
    return hmac.compare_digest(cand_b64, stored_hash_b64)


def dummy_password_verify(password: str, iterations: int = PBKDF2_ITERATIONS) -> None:
    """Timing equalization for unknown-username logins to prevent user enumeration."""
    hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), b"care_desk_dummy!", iterations)


# ---------------- RFC 6238 TOTP MFA (pure stdlib) ----------------
def generate_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def totp_code(secret_b32: str, for_time: Optional[float] = None, period: int = 30, digits: int = 6) -> str:
    pad = "=" * ((8 - len(secret_b32) % 8) % 8)
    key = base64.b32decode(secret_b32.upper() + pad, casefold=True)
    counter = int((time.time() if for_time is None else for_time) // period)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(code_int).zfill(digits)


def verify_totp(secret_b32: str, code: str, for_time: Optional[float] = None, window: int = 1, period: int = 30) -> bool:
    now = time.time() if for_time is None else for_time
    clean = str(code).strip()
    if not clean.isdigit() or len(clean) != 6:
        return False
    for delta in range(-window, window + 1):
        if hmac.compare_digest(totp_code(secret_b32, for_time=now + delta * period, period=period), clean):
            return True
    return False


# ---------------- Pinned-Algorithm HS256 JWT ----------------
def _b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64u_decode(seg: str) -> bytes:
    pad = "=" * ((4 - len(seg) % 4) % 4)
    return base64.urlsafe_b64decode(seg + pad)


def create_access_token(user_id: str, role: str, secret: str, ttl_sec: int = ACCESS_TOKEN_TTL_SEC, now: Optional[float] = None) -> str:
    ts = int(time.time() if now is None else now)
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {"sub": user_id, "role": role, "iat": ts, "exp": ts + ttl_sec, "jti": secrets.token_hex(12)}
    signing_input = f"{_b64u_encode(json.dumps(header, separators=(',',':')).encode())}.{_b64u_encode(json.dumps(payload, separators=(',',':')).encode())}"
    sig = hmac.new(secret.encode("utf-8"), signing_input.encode("ascii"), hashlib.sha256).digest()
    return f"{signing_input}.{_b64u_encode(sig)}"


def verify_access_token(token: str, secret: str, now: Optional[float] = None) -> Dict:
    """Strictly pins alg=='HS256'; rejects 'none', mismatched alg, tampering, or expired exp."""
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("Invalid token structure")
    h_b64, p_b64, s_b64 = parts
    header = json.loads(_b64u_decode(h_b64).decode("utf-8"))
    if header.get("alg") != "HS256" or header.get("typ") != "JWT":
        raise ValueError("Disallowed JWT algorithm")
    signing_input = f"{h_b64}.{p_b64}".encode("ascii")
    expected_sig = _b64u_encode(hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest())
    if not hmac.compare_digest(expected_sig, s_b64):
        raise ValueError("Invalid token signature")
    payload = json.loads(_b64u_decode(p_b64).decode("utf-8"))
    ts = int(time.time() if now is None else now)
    if int(payload.get("exp", 0)) <= ts:
        raise ValueError("Token expired")
    return payload


def hash_refresh_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


# ---------------- Field-Level Authenticated Encryption (Fernet / AES-128-CBC + HMAC-SHA256) ----------------
class FieldCipher:
    def __init__(self, key: Optional[bytes] = None):
        self._fernet = Fernet(key if key is not None else Fernet.generate_key())

    def encrypt(self, plaintext: str) -> str:
        return self._fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")

    def decrypt(self, ciphertext: str) -> str:
        return self._fernet.decrypt(ciphertext.encode("ascii")).decode("utf-8")


# ---------------- Sliding-Window Rate Limiter ----------------
class SlidingWindowLimiter:
    def __init__(self, max_requests: int = 10, window_sec: float = 60.0):
        self.max_requests = max_requests
        self.window_sec = window_sec
        self._hits: Dict[str, deque] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, now: Optional[float] = None) -> bool:
        ts = time.monotonic() if now is None else now
        with self._lock:
            q = self._hits.setdefault(key, deque())
            cutoff = ts - self.window_sec
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= self.max_requests:
                return False
            q.append(ts)
            return True
