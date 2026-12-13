"""Usage metering: one JSON line per screening, plus a summary over them.

Each event records WHAT happened (provider, tokens, cost, latency, verdict),
never WHO or WHAT WAS SCREENED. No resume text, job description, name or IP
is ever written, so the log is safe to keep, share, or show.

Events go to two places: stdout (Vercel and most hosts capture it even when
the filesystem is read-only) and a local JSONL file when one is writable.
"""
import hashlib
import json
import math
import os
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import litellm

_PROCESS_SALT = os.urandom(16).hex()
USAGE_LOG_PATH = Path(os.environ.get("USAGE_LOG_PATH") or Path(__file__).parent / "usage_log.jsonl")


def estimate_cost_usd(model_id: str | None, usage: dict) -> float:
    """Dollar estimate from real token counts, priced with litellm's
    maintained table for the model that actually served the call."""
    if not model_id:
        return 0.0
    pricing = litellm.model_cost.get(model_id) or litellm.model_cost.get(model_id.split("/")[-1]) or {}
    return usage.get("inputTokens", 0) * pricing.get("input_cost_per_token", 0) + usage.get(
        "outputTokens", 0
    ) * pricing.get("output_cost_per_token", 0)


def visitor_token(visitor: str, day: str | None = None) -> str:
    """Anonymous per-day visitor token: a salted hash that changes every UTC
    day, so "how many distinct people used it today" is countable but nobody
    can be followed across days and the IP can't be recovered from the log.
    The salt is per-process unless VISITOR_SALT is set."""
    day = day or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    salt = os.environ.get("VISITOR_SALT") or _PROCESS_SALT
    return hashlib.sha256(f"{salt}|{day}|{visitor}".encode()).hexdigest()[:12]


def record_usage(event: dict, path: Path | None = None) -> dict:
    """Stamp, print and (best effort) append one usage event."""
    stamped = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), **event}
    line = json.dumps(stamped, separators=(",", ":"))
    print(f"USAGE {line}", file=sys.stdout, flush=True)
    try:
        with open(path or USAGE_LOG_PATH, "a") as f:
            f.write(line + "\n")
    except OSError:
        pass  # read-only filesystem (serverless): stdout already has it
    return stamped


def read_events(path: Path | None = None) -> list[dict]:
    target = path or USAGE_LOG_PATH
    if not Path(target).exists():
        return []
    events = []
    for line in Path(target).read_text().splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue  # a torn last line should not break the report
    return events


def _percentile(sorted_values: list[float], pct: float) -> float:
    """Nearest-rank percentile."""
    if not sorted_values:
        return 0.0
    rank = max(1, math.ceil(pct / 100 * len(sorted_values)))
    return sorted_values[rank - 1]


def summarize(events: list[dict]) -> dict:
    ok = [e for e in events if e.get("status") == "ok"]
    errors = [e for e in events if e.get("status") != "ok"]
    latencies = sorted(e.get("latency_seconds", 0.0) for e in ok)
    total_cost = sum(e.get("cost_usd", 0.0) for e in ok)

    by_provider: dict[str, dict] = defaultdict(lambda: {"count": 0, "cost_usd": 0.0})
    by_day: dict[str, dict] = defaultdict(lambda: {"count": 0, "cost_usd": 0.0})
    visitors_by_day: dict[str, set] = defaultdict(set)
    for e in ok:
        provider = e.get("model") or "unknown"
        by_provider[provider]["count"] += 1
        by_provider[provider]["cost_usd"] += e.get("cost_usd", 0.0)
        day = (e.get("ts") or "")[:10] or "unknown"
        by_day[day]["count"] += 1
        by_day[day]["cost_usd"] += e.get("cost_usd", 0.0)
        if e.get("visitor"):
            visitors_by_day[day].add(e["visitor"])

    return {
        # Tokens rotate daily, so this is distinct visitor-days: an upper bound
        # on distinct people (someone returning on two days counts twice).
        "visitor_days": sum(len(v) for v in visitors_by_day.values()),
        "visitors_by_day": {d: len(v) for d, v in sorted(visitors_by_day.items())},
        "screenings": len(ok),
        "errors": len(errors),
        "error_rate": round(len(errors) / len(events), 4) if events else 0.0,
        "total_cost_usd": round(total_cost, 6),
        "avg_cost_usd": round(total_cost / len(ok), 6) if ok else 0.0,
        "latency_p50_seconds": round(_percentile(latencies, 50), 2),
        "latency_p95_seconds": round(_percentile(latencies, 95), 2),
        "fallback_calls": sum(1 for e in ok if e.get("fallback")),
        "verdicts": dict(Counter(e.get("verdict", "unknown") for e in ok)),
        "by_model": {k: {"count": v["count"], "cost_usd": round(v["cost_usd"], 6)} for k, v in by_provider.items()},
        "by_day": {k: {"count": v["count"], "cost_usd": round(v["cost_usd"], 6)} for k, v in sorted(by_day.items())},
    }
