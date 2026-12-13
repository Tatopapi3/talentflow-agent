"""Create a real Google Calendar event for an approved interview slot.

Ported from TalentFlow-recruiter's talentflow/tools/create_interview_event.py.
Deliberately its own file, separate from get_calendar_slots.py: that module
only ever requests calendar.readonly and cannot write anything. This one
requests calendar.events (create/update, not full calendar-admin scope) and
can create real events with real attendees.
"""

from __future__ import annotations

import os
from typing import Any

from dotenv import load_dotenv

load_dotenv()

# create/update events only — not the full "calendar" scope, which also
# allows deleting calendars and changing sharing/ACL settings.
CALENDAR_WRITE_SCOPES = ["https://www.googleapis.com/auth/calendar.events"]

# Separate token cache from get_calendar_slots.py's token.json
# (calendar.readonly only) — write access requires its own explicit
# one-time OAuth consent, rather than silently inheriting from the
# read-only token.
_WRITE_TOKEN_PATH = "token_write.json"


def _get_google_write_credentials():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    refresh_token = os.environ.get("GOOGLE_WRITE_REFRESH_TOKEN") or os.environ.get("GOOGLE_REFRESH_TOKEN")
    if refresh_token:
        creds = Credentials(
            token=None,
            refresh_token=refresh_token,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=os.environ["GOOGLE_CLIENT_ID"],
            client_secret=os.environ["GOOGLE_CLIENT_SECRET"],
            scopes=CALENDAR_WRITE_SCOPES,
        )
        creds.refresh(Request())
        return creds

    creds = None
    if os.path.exists(_WRITE_TOKEN_PATH):
        creds = Credentials.from_authorized_user_file(_WRITE_TOKEN_PATH, CALENDAR_WRITE_SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file("credentials.json", CALENDAR_WRITE_SCOPES)
            creds = flow.run_local_server(port=0)
        with open(_WRITE_TOKEN_PATH, "w") as f:
            f.write(creds.to_json())
    return creds


def create_interview_event_real(
    candidate_name: str,
    slot: dict[str, str],
    panel: list[str],
    job_title: str,
) -> dict[str, Any]:
    """Create a real event on the primary Google Calendar for an approved
    interview slot.

    slot: a free_blocks-shaped dict ({"start": iso-datetime, "end": iso-datetime}).
    panel: interview panel — listed in the event description as plain text,
    never as structured attendees.

    Deliberately does NOT set an "attendees" field at all. The previous
    version did, gated behind sendUpdates="none" to suppress Google's
    invite-email notifications — but that guarantee turned out to be
    unreliable in practice: a real run against a placeholder panel address
    (a nonexistent domain, so nothing was actually delivered to a person)
    still produced a real outbound delivery attempt and a bounce-retry
    notification, meaning sendUpdates="none" did not fully suppress
    Calendar's own invite-email subsystem the way its documentation
    suggests. Rather than continue relying on a flag that doesn't hold up,
    this removes the mechanism the flag was trying to suppress: with no
    attendees on the event at all, there is no invite-email subsystem to
    fire in the first place. The candidate was never added as an attendee
    either way, so this only changes how the panel is represented.
    """
    from googleapiclient.discovery import build

    creds = _get_google_write_credentials()
    service = build("calendar", "v3", credentials=creds)

    panel_line = f"Interview panel: {', '.join(panel)}" if panel else "Interview panel: TBD"
    event_body = {
        "summary": f"Interview: {candidate_name} — {job_title}",
        "description": panel_line,
        "start": {"dateTime": slot["start"]},
        "end": {"dateTime": slot["end"]},
    }

    created = service.events().insert(
        calendarId="primary",
        body=event_body,
    ).execute()

    return {
        "event_id": created["id"],
        "html_link": created.get("htmlLink"),
        "summary": created.get("summary"),
        "start": created["start"].get("dateTime"),
        "end": created["end"].get("dateTime"),
        "description": created.get("description"),
    }


def delete_interview_event_real(event_id: str) -> None:
    """Delete a real event by id — used to clean up test/demo-rehearsal
    events. Same write credentials/scope as create_interview_event_real."""
    from googleapiclient.discovery import build

    creds = _get_google_write_credentials()
    service = build("calendar", "v3", credentials=creds)
    service.events().delete(calendarId="primary", eventId=event_id, sendUpdates="none").execute()
