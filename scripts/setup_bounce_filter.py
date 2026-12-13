"""One-time setup: create a Gmail filter that auto-trashes the bounce/delay
notifications still arriving from queued invite-email attempts sent to the
placeholder "company.com" panel addresses before create_interview_event.py
was fixed to stop adding attendees at all (see that file's docstring).

Those queued deliveries can't be cancelled retroactively — no Gmail API
exposes "cancel an in-flight bounce retry" — so this only stops the noise
in the inbox, not the underlying (harmless, since the domain doesn't
resolve) retries themselves, which will expire on Google's own timeline.

Deliberately its own file/scope/token, same pattern as every other Google
integration here: gmail.settings.basic is ONLY what's needed to manage
filters — no broader gmail.modify/gmail.readonly access to the rest of the
inbox. Separate token cache (token_gmail_settings.json) from
token_gmail.json's gmail.compose scope.

The filter is deliberately narrow — it matches bounce notifications that
specifically mention "company.com" (the fake test domain), not every
Mail Delivery Subsystem message ever. A real future bounce to a real
address still reaches the inbox normally.

Usage (one-time, requires an interactive browser OAuth consent):
    python scripts/setup_bounce_filter.py
"""

from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()

GMAIL_SETTINGS_SCOPES = ["https://www.googleapis.com/auth/gmail.settings.basic"]
_TOKEN_PATH = "token_gmail_settings.json"


def _get_credentials():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    refresh_token = os.environ.get("GOOGLE_GMAIL_SETTINGS_REFRESH_TOKEN") or os.environ.get("GOOGLE_REFRESH_TOKEN")
    if refresh_token:
        creds = Credentials(
            token=None,
            refresh_token=refresh_token,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=os.environ["GOOGLE_CLIENT_ID"],
            client_secret=os.environ["GOOGLE_CLIENT_SECRET"],
            scopes=GMAIL_SETTINGS_SCOPES,
        )
        creds.refresh(Request())
        return creds

    creds = None
    if os.path.exists(_TOKEN_PATH):
        creds = Credentials.from_authorized_user_file(_TOKEN_PATH, GMAIL_SETTINGS_SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file("credentials.json", GMAIL_SETTINGS_SCOPES)
            creds = flow.run_local_server(port=0)
        with open(_TOKEN_PATH, "w") as f:
            f.write(creds.to_json())
    return creds


def main() -> None:
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError

    creds = _get_credentials()
    service = build("gmail", "v1", credentials=creds)

    filter_body = {
        "criteria": {
            "from": "mail-delivery-subsystem",
            "subject": "Delivery Status Notification",
            "query": "company.com",
        },
        "action": {
            "removeLabelIds": ["INBOX"],
            "addLabelIds": ["TRASH"],
        },
    }

    try:
        created = service.users().settings().filters().create(userId="me", body=filter_body).execute()
    except HttpError as error:
        print(f"Failed to create filter: {error}")
        return

    print("Filter created:", created)
    print("\nFuture bounce notifications mentioning 'company.com' will be")
    print("auto-trashed. Existing ones already in your inbox are unaffected —")
    print("delete those manually if you want them gone now too.")


if __name__ == "__main__":
    main()
