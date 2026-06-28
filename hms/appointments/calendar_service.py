import logging
from datetime import datetime, timezone as dt_tz

from googleapiclient.discovery import build

logger = logging.getLogger(__name__)


def create_calendar_event(credentials, title: str, date, start_time, end_time, description: str = ""):
    """Create a Google Calendar event. Returns event id or None on failure."""
    if not credentials:
        return None
    try:
        service = build("calendar", "v3", credentials=credentials)
        start_dt = datetime.combine(date, start_time).replace(tzinfo=dt_tz.utc)
        end_dt = datetime.combine(date, end_time).replace(tzinfo=dt_tz.utc)
        event = {
            "summary": title,
            "description": description,
            "start": {"dateTime": start_dt.isoformat(), "timeZone": "UTC"},
            "end": {"dateTime": end_dt.isoformat(), "timeZone": "UTC"},
        }
        created = service.events().insert(calendarId="primary", body=event).execute()
        return created.get("id")
    except Exception as exc:
        logger.error(f"Google Calendar error: {exc}")
        return None
