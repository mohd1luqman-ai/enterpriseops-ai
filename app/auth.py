from dataclasses import dataclass
from fastapi import Header, HTTPException, status


@dataclass(frozen=True)
class Actor:
    actor_id: str
    role: str


# Demo token registry; replace with OIDC/JWT validation in production
TOKEN_DIRECTORY: dict[str, Actor] = {
    "tok-analyst-001": Actor(actor_id="u_analyst_1", role="analyst"),
    "tok-manager-001": Actor(actor_id="u_manager_1", role="manager"),
    "tok-admin-001": Actor(actor_id="u_admin_1", role="admin"),
}


def get_current_actor(authorization: str = Header(default="")) -> Actor:
    if not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or malformed Bearer token.",
        )
    token = authorization.removeprefix("Bearer ").strip()
    actor = TOKEN_DIRECTORY.get(token)
    if not actor:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid token.",
        )
    return actor


def require_roles(actor: Actor, allowed_roles: set[str]) -> None:
    if actor.role not in allowed_roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{actor.role}' lacks permission for this action.",
        )
