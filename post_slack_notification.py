"""Post a real Slack notification for a scheduled interview.

Ported from TalentFlow-recruiter's talentflow/tools/post_slack_notification.py.
Deliberately kept in its own file, mirroring create_interview_event.py and
create_gmail_draft.py's pattern: a distinct external capability gets its own
file. Slack differs from Calendar/Gmail in credential shape — a static bot
token (SLACK_BOT_TOKEN in .env) rather than an OAuth flow with a cached
token file.

Scope: chat:write (post/delete the bot's own messages) plus channels:read
and groups:read (public and private channel listing, for _resolve_channel_id
below) — the Slack app must have these scopes granted and be reinstalled to
the workspace, or channel-name resolution will fail with missing_scope.
Still no channel-history reads, no user data, no joining channels.

SLACK_NOTIFY_CHANNEL defaults to a literal channel ID rather than a #name —
conversations_list (used to resolve a name to an ID) hit a real Slack API
rate limit during testing; passing an ID directly skips that lookup.
"""

from __future__ import annotations

import os
import re
from typing import Any

from dotenv import load_dotenv

load_dotenv()

_CHANNEL_ID_PATTERN = re.compile(r"^[CGD][A-Z0-9]{8,}$")


def _resolve_channel_id(client, channel: str) -> str:
    """Resolve a #name or bare-name channel to its real Slack channel ID.
    An already-valid-looking ID (e.g. C0123456789) is returned unchanged."""
    if _CHANNEL_ID_PATTERN.match(channel):
        return channel

    from slack_sdk.errors import SlackApiError

    target_name = channel.lstrip("#")
    cursor = None
    try:
        while True:
            response = client.conversations_list(
                types="public_channel,private_channel",
                cursor=cursor,
                limit=200,
            )
            for candidate in response["channels"]:
                if candidate["name"] == target_name:
                    return candidate["id"]
            cursor = response.get("response_metadata", {}).get("next_cursor")
            if not cursor:
                break
    except SlackApiError as error:
        raise RuntimeError(
            f"Slack API error while resolving channel {channel!r}: {error.response['error']}"
        ) from error

    raise RuntimeError(f"Slack channel not found: {channel!r} (is the bot a member of it?)")


def post_slack_notification_real(channel: str, message: str) -> dict[str, Any]:
    """Post a real Slack message via chat.postMessage. `channel` may be a
    #name, a bare name, or a real channel ID, all resolved the same way."""
    from slack_sdk import WebClient
    from slack_sdk.errors import SlackApiError

    client = WebClient(token=os.environ["SLACK_BOT_TOKEN"])
    channel_id = _resolve_channel_id(client, channel)
    try:
        response = client.chat_postMessage(channel=channel_id, text=message)
    except SlackApiError as error:
        raise RuntimeError(f"Slack API error: {error.response['error']}") from error

    return {
        "channel": response["channel"],
        "ts": response["ts"],
        "message": message,
    }


def delete_slack_message_real(channel: str, ts: str) -> None:
    """Delete a real Slack message by channel + ts — used to clean up test
    messages."""
    from slack_sdk import WebClient
    from slack_sdk.errors import SlackApiError

    client = WebClient(token=os.environ["SLACK_BOT_TOKEN"])
    channel_id = _resolve_channel_id(client, channel)
    try:
        client.chat_delete(channel=channel_id, ts=ts)
    except SlackApiError as error:
        raise RuntimeError(f"Slack API error: {error.response['error']}") from error
