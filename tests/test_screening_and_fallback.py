"""screen_resume_metered and the fallback wrapper's provider tracking, with
fake models and agents. No network, no key."""
import asyncio
from types import SimpleNamespace

import pytest

import agent
import screening


class FakeModel:
    """Stands in for the _FallbackModel the real screener holds."""

    def __init__(self, last_model_id, primary_model_id="claude-sonnet-5"):
        self.last_model_id = last_model_id
        self._primary_model_id = primary_model_id

    def get_config(self):
        return {"model_id": self.last_model_id}


class FakeResult:
    def __init__(self, text, usage):
        self._text = text
        self.metrics = SimpleNamespace(accumulated_usage=usage)

    def __str__(self):
        return self._text


def install(monkeypatch, model, text="Thinking...\nVERDICT: advance\nCONFIDENCE: high", usage=None):
    result = FakeResult(text, usage or {"inputTokens": 1000, "outputTokens": 500})

    class Screener:
        def __init__(self):
            self.model = model

        def __call__(self, prompt):
            return result

    monkeypatch.setattr(agent, "_build_screener_and_prompt", lambda resume, jd: (Screener(), "PROMPT"))


def test_metered_result_is_stripped_and_has_usage(monkeypatch):
    install(monkeypatch, FakeModel("claude-sonnet-5"))
    monkeypatch.setattr(screening.metering.litellm, "model_cost", {"claude-sonnet-5": {"input_cost_per_token": 0.000003, "output_cost_per_token": 0.000015}})
    raw, meta = screening.screen_resume_metered("resume", "jd")
    assert raw.startswith("VERDICT: advance")  # preamble stripped, like every other path
    assert meta["input_tokens"] == 1000 and meta["output_tokens"] == 500
    assert meta["cost_usd"] == pytest.approx(0.0105)
    assert meta["model"] == "claude-sonnet-5" and meta["fallback"] is False
    assert meta["latency_seconds"] >= 0
    assert "resume" not in meta and "jd" not in meta


def test_fallback_call_is_flagged_and_priced_at_the_fallback_rate(monkeypatch):
    install(monkeypatch, FakeModel("openrouter/openai/gpt-4o"))
    monkeypatch.setattr(
        screening.metering.litellm,
        "model_cost",
        {
            "claude-sonnet-5": {"input_cost_per_token": 0.000003, "output_cost_per_token": 0.000015},
            "gpt-4o": {"input_cost_per_token": 0.0000025, "output_cost_per_token": 0.00001},
        },
    )
    _, meta = screening.screen_resume_metered("r", "j")
    assert meta["fallback"] is True
    assert meta["cost_usd"] == pytest.approx(0.0075)  # gpt-4o rate, not the Anthropic one


# ---------------- _FallbackModel provider tracking ----------------

class StreamModel:
    def __init__(self, fail=False):
        self.fail = fail

    async def stream(self, *args, **kwargs):
        if self.fail:
            raise ConnectionError("primary down")
        yield "event-1"
        yield "event-2"


def collect(model):
    async def run():
        return [e async for e in model.stream()]

    return asyncio.run(run())


def make(primary_fails):
    return agent._FallbackModel(
        primary=StreamModel(fail=primary_fails),
        build_fallback=lambda: StreamModel(),
        primary_label="Anthropic",
        fallback_label="OpenRouter",
        primary_model_id="claude-sonnet-5",
        fallback_model_id="openrouter/openai/gpt-4o",
    )


def test_wrapper_records_primary_when_primary_serves():
    model = make(primary_fails=False)
    assert collect(model) == ["event-1", "event-2"]
    assert model.last_model_id == "claude-sonnet-5" and model.last_label == "Anthropic"


def test_wrapper_records_fallback_when_primary_fails():
    model = make(primary_fails=True)
    assert collect(model) == ["event-1", "event-2"]
    assert model.last_model_id == "openrouter/openai/gpt-4o" and model.last_label == "OpenRouter"


def test_calibration_lookup_failure_does_not_break_screening(monkeypatch):
    def broken(_):
        raise RuntimeError("database is read-only")

    monkeypatch.setattr(agent.feedback_store, "get_calibration_examples", broken)
    assert agent._build_calibration_block("any jd") == ""


def test_demo_mode_skips_calibration_entirely(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "1")

    def must_not_run(_):
        raise AssertionError("no feedback database in demo mode")

    monkeypatch.setattr(agent.feedback_store, "get_calibration_examples", must_not_run)
    assert agent._build_calibration_block("any jd") == ""


def test_concurrent_screenings_never_overlap_model_calls(monkeypatch):
    """Two web requests at once must not run two model calls at once (the
    transport breaks across threads' event loops); they queue instead."""
    import threading
    import time as _time

    active, peak, lock = 0, 0, threading.Lock()

    class Screener:
        model = FakeModel("claude-sonnet-5")

        def __call__(self, prompt):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            _time.sleep(0.05)
            with lock:
                active -= 1
            return FakeResult("VERDICT: advance\nCONFIDENCE: high", {"inputTokens": 1, "outputTokens": 1})

    monkeypatch.setattr(agent, "_build_screener_and_prompt", lambda resume, jd: (Screener(), "PROMPT"))
    threads = [threading.Thread(target=screening.screen_resume_metered, args=("r", "j")) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert peak == 1
