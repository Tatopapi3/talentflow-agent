"""Real Google Calendar read for interview scheduling.

Ported from TalentFlow-recruiter's talentflow/tools/get_calendar_slots.py
(get_calendar_slots_real only — this app has no mock calendar reader to
preserve). Same OAuth pattern: InstalledAppFlow + credentials.json for the
first interactive run, cached afterward in token.json (both gitignored,
both expected at the repo root); a GOOGLE_REFRESH_TOKEN env var
short-circuits straight to a refreshed credential for any environment with
no browser/writable filesystem. Only calendar.readonly scope is requested
— this path never writes to a calendar.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()

CALENDAR_SCOPES = ["https://www.googleapis.com/auth/calendar.readonly"]

_WORKING_HOUR_START = 9
_WORKING_HOUR_END = 17
_LOOKAHEAD_CALENDAR_DAYS = 10
_MAX_FREE_SLOTS = 5
_MAX_FREE_SLOTS_PER_DAY = 2
_SLOT_HOURS = 1


def _get_google_credentials():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    refresh_token = os.environ.get("GOOGLE_REFRESH_TOKEN")
    if refresh_token:
        creds = Credentials(
            token=None,
            refresh_token=refresh_token,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=os.environ["GOOGLE_CLIENT_ID"],
            client_secret=os.environ["GOOGLE_CLIENT_SECRET"],
            scopes=CALENDAR_SCOPES,
        )
        creds.refresh(Request())
        return creds

    creds = None
    if os.path.exists("token.json"):
        creds = Credentials.from_authorized_user_file("token.json", CALENDAR_SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file("credentials.json", CALENDAR_SCOPES)
            creds = flow.run_local_server(port=0)
        with open("token.json", "w") as f:
            f.write(creds.to_json())
    return creds


def _overlaps_any(start: datetime, end: datetime, busy: list[dict[str, datetime]]) -> bool:
    return any(start < b["end"] and b["start"] < end for b in busy)


def _compute_free_slots(busy: list[dict[str, datetime]], tz: ZoneInfo) -> list[tuple[datetime, datetime]]:
    """1-hour candidate slots within working hours (9am-5pm, weekdays) over
    the next _LOOKAHEAD_CALENDAR_DAYS days, skipping anything overlapping a
    real busy block. Capped at _MAX_FREE_SLOTS_PER_DAY per day so results
    spread across the lookahead window rather than exhausting
    _MAX_FREE_SLOTS on the first open day."""
    free: list[tuple[datetime, datetime]] = []
    now = datetime.now(tz)

    for day_offset in range(_LOOKAHEAD_CALENDAR_DAYS):
        if len(free) >= _MAX_FREE_SLOTS:
            break
        day = (now + timedelta(days=day_offset)).date()
        if day.weekday() >= 5:  # skip Saturday/Sunday
            continue

        slots_today = 0
        for hour in range(_WORKING_HOUR_START, _WORKING_HOUR_END, _SLOT_HOURS):
            if slots_today >= _MAX_FREE_SLOTS_PER_DAY or len(free) >= _MAX_FREE_SLOTS:
                break
            slot_start = datetime(day.year, day.month, day.day, hour, 0, tzinfo=tz)
            slot_end = slot_start + timedelta(hours=_SLOT_HOURS)
            if slot_start < now:
                continue
            if _overlaps_any(slot_start, slot_end, busy):
                continue
            free.append((slot_start, slot_end))
            slots_today += 1

    return free


def _interview_panel() -> list[str]:
    raw = os.environ.get("INTERVIEW_PANEL", "")
    return [email.strip() for email in raw.split(",") if email.strip()]


def get_calendar_slots_real(candidate_ids: list[str] | None = None) -> dict[str, Any]:
    """Real Google Calendar read (the authenticated user's primary calendar).

    Panel emails aren't derivable from a personal calendar read (that's
    business context, not calendar data) — sourced from the INTERVIEW_PANEL
    env var instead of a data file, since this app has none.
    """
    from googleapiclient.discovery import build

    creds = _get_google_credentials()
    service = build("calendar", "v3", credentials=creds)

    calendar_meta = service.calendars().get(calendarId="primary").execute()
    tz_name = calendar_meta.get("timeZone", "America/New_York")
    tz = ZoneInfo(tz_name)

    now = datetime.now(tz)
    time_max = now + timedelta(days=_LOOKAHEAD_CALENDAR_DAYS + 1)

    freebusy = service.freebusy().query(
        body={
            "timeMin": now.isoformat(),
            "timeMax": time_max.isoformat(),
            "items": [{"id": "primary"}],
        }
    ).execute()
    raw_busy = freebusy["calendars"]["primary"].get("busy", [])
    busy_dt = [
        {
            "start": datetime.fromisoformat(b["start"]).astimezone(tz),
            "end": datetime.fromisoformat(b["end"]).astimezone(tz),
        }
        for b in raw_busy
    ]

    free_dt = _compute_free_slots(busy_dt, tz)

    free_blocks = [{"start": start.isoformat(), "end": end.isoformat()} for start, end in free_dt]
    busy_blocks = [{"start": b["start"].isoformat(), "end": b["end"].isoformat()} for b in busy_dt]
    proposed_slots = [start.strftime("%Y-%m-%d %H:%M:%S %Z") for start, _ in free_dt[:3]]

    return {
        "panel": _interview_panel(),
        "timezone": tz_name,
        "free_blocks": free_blocks,
        "busy_blocks": busy_blocks,
        "proposed_slots": proposed_slots,
        "candidate_ids": candidate_ids or [],
    }
