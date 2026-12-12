"""Metered screening: one model call, with token, cost and latency figures.

screen_resume() runs talentflow_agent, which costs two extra full model
completions (deciding to call the tool, then writing a final answer that
screen_resume() throws away). This calls the same underlying screener the
tool uses, directly, so the result is the same text for one call instead of
three, and the usage numbers come straight off that call.
"""
import time

import agent
import metering


def screen_resume_metered(resume_text: str, job_description: str) -> tuple[str, dict]:
    """Return (raw_result_text, meta). meta never contains the inputs."""
    screener, prompt = agent._build_screener_and_prompt(resume_text, job_description)
    start = time.monotonic()
    response = screener(prompt)
    elapsed = time.monotonic() - start

    usage = response.metrics.accumulated_usage
    model = screener.model
    model_id = getattr(model, "last_model_id", None) or model.get_config().get("model_id")
    primary_id = getattr(model, "_primary_model_id", None)

    meta = {
        "model": model_id,
        "fallback": bool(primary_id and model_id and model_id != primary_id),
        "input_tokens": usage.get("inputTokens", 0),
        "output_tokens": usage.get("outputTokens", 0),
        "cost_usd": round(metering.estimate_cost_usd(model_id, usage), 6),
        "latency_seconds": round(elapsed, 3),
    }
    return agent.strip_to_verdict(str(response)), meta
