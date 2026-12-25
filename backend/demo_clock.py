"""Server-side persisted demo clock helper for time-based overdue sweeps & escalations."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

from backend.models import AppState, utcnow

DEMO_OFFSET_KEY = "demo_clock_offset_days"


def get_demo_offset_days(db: Optional[Session] = None) -> int:
    """Return persisted demo clock offset in whole days (defaults to 0)."""
    def _read(session: Session) -> int:
        row = session.get(AppState, DEMO_OFFSET_KEY)
        if row is None:
            return 0
        try:
            return max(0, int(row.value))
        except (TypeError, ValueError):
            return 0

    if db is not None:
        return _read(db)

    from backend.db import SessionLocal

    try:
        with SessionLocal() as session:
            return _read(session)
    except Exception:
        return 0


def set_demo_offset_days(db: Session, offset_days: int) -> int:
    """Persist demo clock offset in days (clamped to >= 0)."""
    clamped = max(0, int(offset_days))
    row = db.get(AppState, DEMO_OFFSET_KEY)
    if row is None:
        row = AppState(key=DEMO_OFFSET_KEY, value=str(clamped), updated_at=utcnow())
        db.add(row)
    else:
        row.value = str(clamped)
        row.updated_at = utcnow()
    db.flush()
    return clamped


def get_demo_now(db: Optional[Session] = None) -> datetime:
    """Return current UTC datetime shifted by the persisted demo clock offset."""
    offset = get_demo_offset_days(db)
    return datetime.now(timezone.utc) + timedelta(days=offset)


def get_demo_today(db: Optional[Session] = None) -> date:
    """Return current UTC date shifted by the persisted demo clock offset."""
    return get_demo_now(db).date()

