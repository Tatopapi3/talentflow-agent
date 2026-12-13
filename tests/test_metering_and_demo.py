"""Metering, demo limits, and the server routes that use them. The model call
is stubbed everywhere, so none of this needs an API key or costs anything."""
import json

import pytest

import demo_guard
import metering
import server

ADVANCE = """VERDICT: advance
CONFIDENCE: high
MATCHED REQUIREMENTS:
- Python (required): "6 years of Python" — relevance: core
MISSING REQUIREMENTS:
none
HIGHLIGHT MORE:
"""

META = {
    "model": "claude-sonnet-5",
    "fallback": False,
    "input_tokens": 1200,
    "output_tokens": 800,
    "cost_usd": 0.0123,
    "latency_seconds": 4.2,
}


# ---------------- metering ----------------

def test_cost_uses_the_pricing_of_the_model_that_served_the_call(monkeypatch):
    monkeypatch.setattr(
        metering.litellm,
        "model_cost",
        {
            "primary": {"input_cost_per_token": 0.000003, "output_cost_per_token": 0.000015},
            "gpt-4o": {"input_cost_per_token": 0.0000025, "output_cost_per_token": 0.00001},
        },
    )
    usage = {"inputTokens": 1000, "outputTokens": 1000}
    assert metering.estimate_cost_usd("primary", usage) == pytest.approx(0.018)
    # An OpenRouter-style id falls back to its bare model name's price.
    assert metering.estimate_cost_usd("openrouter/openai/gpt-4o", usage) == pytest.approx(0.0125)
    assert metering.estimate_cost_usd(None, usage) == 0.0
    assert metering.estimate_cost_usd("unknown-model", usage) == 0.0


def test_record_usage_writes_jsonl_and_prints(tmp_path, capsys):
    log = tmp_path / "usage.jsonl"
    metering.record_usage({"status": "ok", "verdict": "advance", "cost_usd": 0.01}, path=log)
    line = json.loads(log.read_text().splitlines()[0])
    assert line["verdict"] == "advance" and "ts" in line
    assert capsys.readouterr().out.startswith("USAGE {")


def test_record_usage_survives_a_read_only_filesystem(tmp_path, capsys):
    metering.record_usage({"status": "ok"}, path=tmp_path / "missing-dir" / "usage.jsonl")
    assert "USAGE" in capsys.readouterr().out


def test_read_events_skips_torn_lines(tmp_path):
    log = tmp_path / "u.jsonl"
    log.write_text('{"status":"ok"}\n{"status":"ok"\n{"status":"error"}\n')
    assert [e["status"] for e in metering.read_events(log)] == ["ok", "error"]
    assert metering.read_events(tmp_path / "nope.jsonl") == []


def test_summarize():
    events = [
        {"ts": "2026-12-01T10:00:00+00:00", "status": "ok", "verdict": "advance", "model": "m1", "cost_usd": 0.01, "latency_seconds": 2.0},
        {"ts": "2026-12-01T11:00:00+00:00", "status": "ok", "verdict": "reject", "model": "m1", "cost_usd": 0.03, "latency_seconds": 4.0},
        {"ts": "2026-12-02T11:00:00+00:00", "status": "ok", "verdict": "advance", "model": "m2", "cost_usd": 0.02, "latency_seconds": 10.0, "fallback": True},
        {"ts": "2026-12-02T12:00:00+00:00", "status": "error"},
    ]
    s = metering.summarize(events)
    assert s["screenings"] == 3 and s["errors"] == 1 and s["error_rate"] == 0.25
    assert s["total_cost_usd"] == pytest.approx(0.06) and s["avg_cost_usd"] == pytest.approx(0.02)
    assert s["latency_p50_seconds"] == 4.0 and s["latency_p95_seconds"] == 10.0
    assert s["fallback_calls"] == 1
    assert s["verdicts"] == {"advance": 2, "reject": 1}
    assert s["by_day"]["2026-12-01"]["count"] == 2
    assert s["by_model"]["m2"]["count"] == 1


def test_summarize_empty():
    s = metering.summarize([])
    assert s["screenings"] == 0 and s["avg_cost_usd"] == 0.0 and s["latency_p95_seconds"] == 0.0


# ---------------- demo guard ----------------

@pytest.fixture(autouse=True)
def clean_guard(monkeypatch):
    monkeypatch.delenv("DEMO_MODE", raising=False)
    monkeypatch.delenv("DEMO_DAILY_LIMIT", raising=False)
    monkeypatch.delenv("DEMO_GLOBAL_DAILY_LIMIT", raising=False)
    demo_guard.reset()


def test_outside_demo_mode_only_hard_size_caps_apply():
    assert demo_guard.check_and_count("r", "j", "v") is None
    assert "too long" in demo_guard.check_and_count("x" * (demo_guard.HARD_MAX_RESUME_CHARS + 1), "j", "v")
    for _ in range(50):  # no daily limit outside demo mode
        assert demo_guard.check_and_count("r", "j", "v") is None


def test_demo_mode_limits_each_visitor_per_day(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "1")
    monkeypatch.setenv("DEMO_DAILY_LIMIT", "2")
    assert demo_guard.check_and_count("r", "j", "a", now=0) is None
    assert demo_guard.check_and_count("r", "j", "a", now=1) is None
    assert "free screenings" in demo_guard.check_and_count("r", "j", "a", now=2)
    assert demo_guard.check_and_count("r", "j", "b", now=2) is None  # someone else is fine
    # The window rolls over after a day.
    assert demo_guard.check_and_count("r", "j", "a", now=demo_guard.DAY_SECONDS + 5) is None


def test_demo_mode_has_a_global_cap(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "1")
    monkeypatch.setenv("DEMO_GLOBAL_DAILY_LIMIT", "2")
    assert demo_guard.check_and_count("r", "j", "a", now=0) is None
    assert demo_guard.check_and_count("r", "j", "b", now=0) is None
    assert "daily limit" in demo_guard.check_and_count("r", "j", "c", now=0)


def test_demo_mode_has_tighter_size_caps(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "1")
    assert "too long" in demo_guard.check_and_count("x" * (demo_guard.DEMO_MAX_RESUME_CHARS + 1), "j", "v")
    assert "too long" in demo_guard.check_and_count("r", "x" * (demo_guard.DEMO_MAX_JD_CHARS + 1), "v")


def test_refused_requests_are_not_counted(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "1")
    monkeypatch.setenv("DEMO_DAILY_LIMIT", "1")
    demo_guard.check_and_count("x" * 99999, "j", "a", now=0)  # refused: too long
    assert demo_guard.check_and_count("r", "j", "a", now=1) is None


def test_bad_env_values_fall_back_to_defaults(monkeypatch):
    monkeypatch.setenv("DEMO_DAILY_LIMIT", "lots")
    assert demo_guard.per_visitor_limit() == 8


# ---------------- server routes ----------------

@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(metering, "USAGE_LOG_PATH", tmp_path / "usage.jsonl")
    monkeypatch.setattr(server, "screen_resume_metered", lambda resume, jd: (ADVANCE, dict(META)))
    server.app.config["TESTING"] = True
    return server.app.test_client()


def screen(client, **extra):
    data = {"job_description": "Backend role", "resume_text": "Jane, 6 years Python", **extra}
    return client.post("/api/screen", data=data, headers={"X-Forwarded-For": "1.2.3.4"})


def test_screen_returns_parsed_result_with_usage_meta(client):
    res = screen(client)
    body = res.get_json()
    assert res.status_code == 200 and body["verdict"] == "advance"
    assert body["meta"] == {"model": "claude-sonnet-5", "latency_seconds": 4.2, "cost_usd": 0.0123}


def test_usage_log_never_contains_resume_text_or_ip(client, tmp_path):
    screen(client)
    logged = (tmp_path / "usage.jsonl").read_text()
    assert "Jane" not in logged and "Backend role" not in logged and "1.2.3.4" not in logged
    event = json.loads(logged.splitlines()[0])
    assert event["status"] == "ok" and event["verdict"] == "advance" and event["cost_usd"] == 0.0123


def test_model_failure_returns_json_error_and_logs_it(client, monkeypatch, tmp_path):
    def boom(resume, jd):
        raise RuntimeError("provider down")

    monkeypatch.setattr(server, "screen_resume_metered", boom)
    res = screen(client)
    assert res.status_code == 502 and res.get_json()["verdict"] == "error"
    assert json.loads((tmp_path / "usage.jsonl").read_text().splitlines()[0])["status"] == "error"


def test_missing_input_is_a_clean_error(client):
    res = client.post("/api/screen", data={"job_description": "", "resume_text": ""})
    assert res.get_json()["verdict"] == "error"


def test_demo_limit_returns_429(client, monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "1")
    monkeypatch.setenv("DEMO_DAILY_LIMIT", "1")
    assert screen(client).status_code == 200
    second = screen(client)
    assert second.status_code == 429 and "free screenings" in second.get_json()["reason"]


def test_demo_feedback_is_not_stored(client, monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "1")

    def must_not_save(*args, **kwargs):
        raise AssertionError("feedback must not be stored in demo mode")

    monkeypatch.setattr(server.feedback_store, "save_feedback", must_not_save)
    res = client.post("/api/feedback", json={"job_description": "jd", "resume_text": "cv", "decision": "advance"})
    assert res.get_json() == {"status": "ok", "stored": False}


def test_samples_are_served_and_unknown_is_404(client):
    ok = client.get("/api/sample/strong").get_json()
    assert ok["status"] == "ok" and "Senior Backend Engineer" in ok["job_description"] and ok["resume_text"]
    assert client.get("/api/sample/nope").status_code == 404


def test_demo_banner_only_in_demo_mode(client, monkeypatch):
    assert b"Public demo" not in client.get("/").data
    monkeypatch.setenv("DEMO_MODE", "1")
    assert b"Public demo" in client.get("/").data


def test_visitor_token_is_stable_within_a_day_and_hides_the_ip():
    a = metering.visitor_token("203.0.113.9", "2026-12-13")
    assert a == metering.visitor_token("203.0.113.9", "2026-12-13")
    assert a != metering.visitor_token("203.0.113.10", "2026-12-13")
    assert a != metering.visitor_token("203.0.113.9", "2026-12-14")  # rotates daily
    assert "203" not in a and len(a) == 12


def test_summary_counts_distinct_visitors_per_day():
    events = [
        {"status": "ok", "ts": "2026-12-13T10:00:00+00:00", "visitor": "aaa"},
        {"status": "ok", "ts": "2026-12-13T11:00:00+00:00", "visitor": "aaa"},
        {"status": "ok", "ts": "2026-12-13T12:00:00+00:00", "visitor": "bbb"},
        {"status": "ok", "ts": "2026-12-14T09:00:00+00:00", "visitor": "ccc"},
    ]
    s = metering.summarize(events)
    assert s["visitors_by_day"] == {"2026-12-13": 2, "2026-12-14": 1}
    assert s["visitor_days"] == 3
