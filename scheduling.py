"""Orchestrates real Calendar/Gmail/Slack actions for an ADVANCE verdict.

No direct equivalent in the source this was ported from — that logic lives
inline in TalentFlow-recruiter's orchestrator.draft_scheduling, but this
app has no orchestrator layer, so it gets one small module of its own.

Each real-write step is independently gated behind its own env flag
(USE_REAL_CALENDAR / USE_REAL_EMAIL / USE_REAL_SLACK, all default false)
and independently try/excepted — a failure in one (e.g. Slack rate-limited)
never prevents the others from being attempted or reported.

The Slack step only fires if the calendar event was also just created
(mirrors the source: a Slack ping about a "scheduled interview" shouldn't
exist if no interview was actually put on a calendar).
"""

from __future__ import annotations

import os
from datetime import datetime
from typing import Any

from create_gmail_draft import build_interview_email_body, create_gmail_draft_real
from create_interview_event import create_interview_event_real
from get_calendar_slots import get_calendar_slots_real
from post_slack_notification import post_slack_notification_real


def _use_real_calendar() -> bool:
    return os.environ.get("USE_REAL_CALENDAR", "false").lower() == "true"


def _use_real_email() -> bool:
    return os.environ.get("USE_REAL_EMAIL", "false").lower() == "true"


def _use_real_slack() -> bool:
    return os.environ.get("USE_REAL_SLACK", "false").lower() == "true"


def _format_slot(slot: dict[str, str] | None) -> str:
    if not slot or not slot.get("start"):
        return "a time to be confirmed"
    try:
        return datetime.fromisoformat(slot["start"]).strftime("%Y-%m-%d %H:%M %Z")
    except ValueError:
        return slot["start"]


def create_schedule(
    candidate_name: str,
    candidate_email: str,
    job_title: str,
    slot: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Real Calendar event + real Gmail draft + real Slack notification for
    one candidate, each independently flag-gated. Any step whose flag is
    off returns null for that field rather than attempting a mock — there
    is nothing meaningful to fake here beyond "this step didn't run".

    slot: the specific {"start", "end"} the user picked from
    /api/available-slots. A human must see and choose the actual day/time
    before anything real is created — this never silently defaults to
    "whatever's first" on the calendar-write path. Only falls back to the
    first free block for the (never-exposed-in-the-UI) case of calling
    this function without a slot at all.
    """
    calendar_info = get_calendar_slots_real()
    free_blocks = calendar_info["free_blocks"]
    proposed_slots = calendar_info["proposed_slots"]
    panel = calendar_info["panel"]
    chosen_slot = slot or (free_blocks[0] if free_blocks else None)

    calendar_event = None
    if _use_real_calendar():
        if not chosen_slot:
            calendar_event = {"created": False, "error": "No free calendar slots found."}
        else:
            try:
                event = create_interview_event_real(
                    candidate_name=candidate_name,
                    slot=chosen_slot,
                    panel=panel,
                    job_title=job_title,
                )
                calendar_event = {"created": True, **event}
            except Exception as error:
                calendar_event = {"created": False, "error": str(error)}

    gmail_draft = None
    if _use_real_email():
        try:
            body = build_interview_email_body(candidate_name, job_title, [_format_slot(chosen_slot)])
            draft = create_gmail_draft_real(
                to=candidate_email,
                subject=f"Interview Invitation — {job_title}",
                body=body,
            )
            gmail_draft = {"created": True, **draft}
        except Exception as error:
            gmail_draft = {"created": False, "error": str(error)}

    slack_notification = None
    if _use_real_slack() and calendar_event is not None and calendar_event.get("created"):
        try:
            slot_desc = _format_slot(chosen_slot)
            message = (
                f"Interview scheduled: *{candidate_name}* for *{job_title}* — {slot_desc}. "
                f"(Draft outreach email pending human review before sending.)"
            )
            result = post_slack_notification_real(
                channel=os.environ.get("SLACK_NOTIFY_CHANNEL", ""),
                message=message,
            )
            slack_notification = {"created": True, **result}
        except Exception as error:
            slack_notification = {"created": False, "error": str(error)}

    return {
        "calendar_event": calendar_event,
        "gmail_draft": gmail_draft,
        "slack_notification": slack_notification,
        "proposed_slots": proposed_slots,
    }
