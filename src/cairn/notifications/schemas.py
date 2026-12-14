from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel

NotificationStatus = Literal["pending", "delivered", "failed"]


class NotificationResult(BaseModel):
    notification_id: str
    kind: str
    payload: dict[str, Any]
    dedup_key: str
    status: NotificationStatus
    attempts: int
    next_attempt_at: datetime
    last_error: str | None = None
    created_at: datetime
    delivered_at: datetime | None = None
