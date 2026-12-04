from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class AlertLogOut(BaseModel):
    id: int
    incident_id: int
    incident_code: str
    alert_type: str
    zone_id: str | None = None
    severity: str
    status: str
    suppression_reason: str | None = None
    fingerprint: str
    message: str
    details: dict[str, Any]
    created_at: datetime


class AlertStatsResponse(BaseModel):
    total: int
    sent: int
    suppressed: int
    suppression_rate_pct: float
    by_type: dict[str, dict[str, int]]
