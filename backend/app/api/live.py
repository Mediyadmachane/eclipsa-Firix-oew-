import sqlite3

from fastapi import APIRouter, HTTPException, Query

from app.core.config import settings
from app.ml.live.store import updates

router = APIRouter()


@router.get("/live/alerts")
def live_alerts(after: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500)):
    try:
        items = updates(settings().report_dir / "live" / "state.sqlite", after, limit)
    except sqlite3.OperationalError:
        raise HTTPException(503, "Live alert store temporarily unavailable") from None
    return dict(items=items, next_cursor=items[-1]["seq"] if items else after)
