import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, TypeVar
from app.config import settings

T = TypeVar("T")


class AuditLogger:
    def __init__(self, log_path: str = settings.audit_log_path) -> None:
        self.log_path = Path(log_path)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

    def write(
        self,
        actor_id: str,
        action: str,
        status: str,
        latency_ms: float,
        metadata: dict[str, Any],
        error: str | None = None,
    ) -> None:
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "actor_id": actor_id,
            "action": action,
            "status": status,
            "latency_ms": round(latency_ms, 2),
            "metadata": metadata,
            "error": error,
        }
        with self.log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")


def run_audited(
    logger: AuditLogger,
    actor_id: str,
    action: str,
    metadata: dict[str, Any],
    fn: Callable[[], T],
) -> T:
    t0 = time.perf_counter()
    try:
        result = fn()
        logger.write(actor_id, action, "success", (time.perf_counter() - t0) * 1000, metadata)
        return result
    except Exception as exc:
        logger.write(
            actor_id,
            action,
            "failure",
            (time.perf_counter() - t0) * 1000,
            metadata,
            error=str(exc),
        )
        raise
