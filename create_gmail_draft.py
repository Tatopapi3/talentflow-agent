"""Create a real Gmail draft for an approved candidate outreach email.

Ported from TalentFlow-recruiter's talentflow/tools/create_gmail_draft.py.
Deliberately its own file, mirroring create_interview_event.py's pattern: a
distinct Google API (Gmail, not Calendar) and its own scope deserve their
own file and their own token cache.
"""

from __future__ import annotations

import base64
import os
from email.message import EmailMessage
from typing import Any

from dotenv import load_dotenv

load_dotenv()

# gmail.compose: create/read/update/delete drafts, and send ONLY drafts a
# human explicitly sends themselves via the Gmail UI. Deliberately not
# gmail.send (would allow sending arbitrary messages programmatically) or
# gmail.modify (broader — labels, trash, etc.) — this is the narrowest scope
# that can create a real draft.
GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.compose"]

# Separate token cache from get_calendar_slots.py's token.json and
# create_interview_event.py's token_write.json — a different Google API and
# scope, so it gets its own explicit one-time OAuth consent.
_GMAIL_TOKEN_PATH = "token_gmail.json"


def _get_google_gmail_credentials():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    refresh_token = os.environ.get("GOOGLE_GMAIL_REFRESH_TOKEN") or os.environ.get("GOOGLE_REFRESH_TOKEN")
    if refresh_token:
        creds = Credentials(
            token=None,
            refresh_token=refresh_token,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=os.environ["GOOGLE_CLIENT_ID"],
            client_secret=os.environ["GOOGLE_CLIENT_SECRET"],
            scopes=GMAIL_SCOPES,
        )
        creds.refresh(Request())
        return creds

    creds = None
    if os.path.exists(_GMAIL_TOKEN_PATH):
        creds = Credentials.from_authorized_user_file(_GMAIL_TOKEN_PATH, GMAIL_SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file("credentials.json", GMAIL_SCOPES)
            creds = flow.run_local_server(port=0)
        with open(_GMAIL_TOKEN_PATH, "w") as f:
            f.write(creds.to_json())
    return creds


def get_gmail_profile_email() -> str:
    """Return the connected Gmail account's own address."""
    from googleapiclient.discovery import build

    creds = _get_google_gmail_credentials()
    service = build("gmail", "v1", credentials=creds)
    profile = service.users().getProfile(userId="me").execute()
    return profile["emailAddress"]


def build_interview_email_body(candidate_name: str, job_title: str, slots: list[str]) -> str:
    """Human-readable email body — no To:/Subject: header lines. Shared by
    the real Gmail draft path. Deliberately avoids the word "send" in this
    candidate-facing text (a recruiter reads this before deciding to send
    it themselves — it should never read as the system claiming it will
    send anything)."""
    first_name = candidate_name.split()[0] if candidate_name.strip() else "there"
    slot_lines = "\n".join(f"- {slot}" for slot in slots) if slots else "- TBD"

    return (
        f"Hi {first_name},\n\n"
        f"Thank you for applying for the {job_title} role — we were impressed with your "
        f"background and would like to move forward with an interview.\n\n"
        f"The conversation will be about 30 minutes with a member of our hiring team, over "
        f"video call. Please let us know which of the following times works best for you, "
        f"or suggest an alternative if none of them fit your schedule:\n\n"
        f"{slot_lines}\n\n"
        f"Once we hear back, we'll follow up with a calendar invite for the confirmed time "
        f"and call details.\n\n"
        f"Looking forward to speaking with you.\n\n"
        f"Best regards,\n"
        f"Talent Acquisition Team"
    )


def create_gmail_draft_real(to: str, subject: str, body: str) -> dict[str, Any]:
    """Create a real Gmail draft in the connected account's Drafts folder.

    Never sends anything — gmail.compose only allows drafts.create, and a
    human still has to open Gmail and click Send themselves.
    """
    from googleapiclient.discovery import build

    creds = _get_google_gmail_credentials()
    service = build("gmail", "v1", credentials=creds)

    message = EmailMessage()
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    encoded_message = base64.urlsafe_b64encode(message.as_bytes()).decode()

    created = service.users().drafts().create(
        userId="me",
        body={"message": {"raw": encoded_message}},
    ).execute()

    return {
        "draft_id": created["id"],
        "message_id": created.get("message", {}).get("id"),
        "to": to,
        "subject": subject,
    }


def delete_gmail_draft_real(draft_id: str) -> None:
    """Delete a real Gmail draft by id — used to clean up test/demo-
    rehearsal drafts."""
    from googleapiclient.discovery import build

    creds = _get_google_gmail_credentials()
    service = build("gmail", "v1", credentials=creds)
    service.users().drafts().delete(userId="me", id=draft_id).execute()
