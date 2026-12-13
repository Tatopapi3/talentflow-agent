"""Input caps and a daily limit, so a public demo can't run up a bill.

Size caps always apply (an oversized paste is a cost risk anywhere); the
per-visitor and global daily limits apply in demo mode. Counters live in
process memory: on serverless each warm instance keeps its own, so treat
these as a speed bump. The hard backstop is a monthly spend limit set in the
Anthropic console.
"""
import os
import time

DAY_SECONDS = 24 * 60 * 60

# Hard ceilings, always on.
HARD_MAX_RESUME_CHARS = 60_000
HARD_MAX_JD_CHARS = 30_000
# Tighter ceilings in demo mode.
DEMO_MAX_RESUME_CHARS = 20_000
DEMO_MAX_JD_CHARS = 10_000


def demo_mode() -> bool:
    return os.environ.get("DEMO_MODE") == "1"


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def per_visitor_limit() -> int:
    return _int_env("DEMO_DAILY_LIMIT", 8)


def global_limit() -> int:
    return _int_env("DEMO_GLOBAL_DAILY_LIMIT", 150)


_visitor_hits: dict[str, list[float]] = {}
_global_hits: list[float] = []


def reset() -> None:
    _visitor_hits.clear()
    _global_hits.clear()


def _recent(hits: list[float], now: float) -> list[float]:
    return [t for t in hits if now - t < DAY_SECONDS]


def check_and_count(resume_text: str, job_description: str, visitor: str, now: float | None = None) -> str | None:
    """Return a user-facing refusal reason, or None if the request may
    proceed (and has been counted)."""
    now = time.time() if now is None else now
    demo = demo_mode()
    max_resume = DEMO_MAX_RESUME_CHARS if demo else HARD_MAX_RESUME_CHARS
    max_jd = DEMO_MAX_JD_CHARS if demo else HARD_MAX_JD_CHARS

    if len(resume_text) > max_resume:
        return f"That resume is too long for {'this demo' if demo else 'TalentFlow'} (limit {max_resume:,} characters)."
    if len(job_description) > max_jd:
        return f"That job description is too long for {'this demo' if demo else 'TalentFlow'} (limit {max_jd:,} characters)."

    if not demo:
        return None

    _global_hits[:] = _recent(_global_hits, now)
    if len(_global_hits) >= global_limit():
        return "The demo has reached its daily limit. Please try again tomorrow, or run TalentFlow locally from the GitHub repo."

    mine = _recent(_visitor_hits.get(visitor, []), now)
    if len(mine) >= per_visitor_limit():
        return f"You've used the demo's {per_visitor_limit()} free screenings for today. Come back tomorrow, or run TalentFlow locally from the GitHub repo."

    mine.append(now)
    _visitor_hits[visitor] = mine
    _global_hits.append(now)
    return None


def remaining_for(visitor: str, now: float | None = None) -> int:
    now = time.time() if now is None else now
    return max(0, per_visitor_limit() - len(_recent(_visitor_hits.get(visitor, []), now)))
