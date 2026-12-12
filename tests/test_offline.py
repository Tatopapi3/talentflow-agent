"""Offline tests: deterministic logic only, no model calls, no API key.

The live eval suite (test_tools.py) checks model judgment and costs money.
This suite checks everything around the model (parsing, scoring, vote
aggregation, the feedback store) so it can run on every push for free.
"""
import pytest

import agent
import feedback_store

ADVANCE = """VERDICT: advance
CONFIDENCE: high
MATCHED REQUIREMENTS:
- Python (required): "6 years of Python" — relevance: core language for the role
- Kubernetes (nice-to-have): "ran EKS clusters" — relevance: deployment
MISSING REQUIREMENTS:
none
HIGHLIGHT MORE:
- Billing service: "owned billing schema" — this is your strongest available evidence for PostgreSQL (currently matched) — suggestion: add scale numbers
"""

REJECT = """VERDICT: reject
CONFIDENCE: high
MATCHED REQUIREMENTS:
- Python (required): "some Python" — relevance: core
MISSING REQUIREMENTS:
- PostgreSQL (required): no evidence found in resume — importance: core datastore
- REST APIs (required): no evidence found in resume — importance: core
- Mentoring (nice-to-have): no evidence found in resume — importance: growth
HIGHLIGHT MORE:
"""

AMBIGUOUS_LOW = """VERDICT: ambiguous
CONFIDENCE: low
MATCHED REQUIREMENTS:
none
MISSING REQUIREMENTS:
- Python (required): no evidence found in resume — importance: core
- PostgreSQL (required): no evidence found in resume — importance: core
HIGHLIGHT MORE:
"""


def test_strip_to_verdict_drops_preamble():
    assert agent.strip_to_verdict("Let me think...\nVERDICT: advance\nx") == "VERDICT: advance\nx"


def test_strip_to_verdict_passes_through_when_absent():
    assert agent.strip_to_verdict("no schema here") == "no schema here"


def test_parse_verdict():
    assert agent.parse_verdict(ADVANCE) == "advance"
    assert agent.parse_verdict("garbage") == ""


def test_extract_section_stops_at_next_header():
    matched = agent.extract_section(ADVANCE, "MATCHED REQUIREMENTS:")
    assert "Python" in matched and "MISSING" not in matched and "billing" not in matched.lower()


def test_extract_section_missing_header_is_empty():
    assert agent.extract_section("VERDICT: advance", "HIGHLIGHT MORE:") == ""


def test_parse_result_advance_structure():
    r = agent.parse_result(ADVANCE)
    assert r["verdict"] == "advance" and r["confidence"] == "high"
    assert [m["priority"] for m in r["matched"]] == ["required", "nice-to-have"]
    assert r["missing"] == []
    assert r["score"] == 100
    assert r["highlights"] and r["highlights"][0]["requirement"].startswith("PostgreSQL")


def test_parse_result_reject_scores_by_weight():
    r = agent.parse_result(REJECT)
    # matched: 1 required (3). missing: 2 required (6) + 1 nice (1). 3/10 = 30.
    assert r["verdict"] == "reject" and r["score"] == 30
    assert len(r["missing"]) == 3


def test_parse_result_error_verdict_carries_reason():
    r = agent.parse_result("VERDICT: error\nREASON: resume unreadable")
    assert r == {"verdict": "error", "reason": "resume unreadable", "raw": "VERDICT: error\nREASON: resume unreadable"}


def test_parse_result_without_verdict_is_error():
    assert agent.parse_result("totally unstructured")["verdict"] == "error"


def test_ambiguous_low_confidence_never_scores_like_a_confirmed_reject():
    r = agent.parse_result(AMBIGUOUS_LOW)
    low, high = agent._AMBIGUOUS_SCORE_BAND
    assert low <= r["score"] <= high


def test_score_required_outweighs_nice_to_have():
    req = [{"priority": "required"}]
    nice = [{"priority": "nice-to-have"}]
    assert agent.compute_match_score(req, nice, "advance", "high") == 75
    assert agent.compute_match_score(nice, req, "reject", "high") == 25


def test_score_is_bounded_and_empty_is_100():
    assert agent.compute_match_score([], [], "advance", "high") == 100
    assert agent.compute_match_score([], [{"priority": "required"}], "reject", "high") == 1


def test_placeholder_lines_are_not_requirements():
    for placeholder in ("none", "N/A", "-", "No missing requirements"):
        assert agent.parse_requirement_lines(placeholder, "importance") == []


def test_unanimous_votes_return_first_result_untouched():
    votes = [{"result": ADVANCE}, {"result": ADVANCE}]
    assert agent.aggregate_votes(votes) == ADVANCE


def test_split_vote_downgrades_to_ambiguous_low_confidence(capsys):
    out = agent.aggregate_votes([{"result": ADVANCE}, {"result": REJECT}])
    assert agent.parse_verdict(out).startswith("ambiguous")
    assert out.startswith("VERDICT: ambiguous (split vote")
    assert "CONFIDENCE: low" in out
    # Still parseable by the normal pipeline.
    assert agent.parse_result(out)["verdict"] == "ambiguous"


def test_three_way_split_uses_first_vote_as_representative(capsys):
    third = ADVANCE.replace("advance", "ambiguous")
    out = agent.aggregate_votes([{"result": ADVANCE}, {"result": REJECT}, {"result": third}])
    assert "vote 1: advance, vote 2: reject, vote 3: ambiguous" in out


def test_override_to_ambiguous_marks_the_override():
    assert agent.override_to_ambiguous(REJECT).startswith("VERDICT: ambiguous (recruiter overrode reject)")


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(feedback_store, "DB_PATH", tmp_path / "feedback.db")


def test_feedback_rejects_invalid_decision(temp_db):
    with pytest.raises(ValueError):
        feedback_store.save_feedback("jd", "resume", "maybe")


def test_calibration_is_exact_match_per_job_description(temp_db):
    feedback_store.save_feedback("JD A", "resume 1", "advance")
    feedback_store.save_feedback("JD B", "resume 2", "reject")
    got = feedback_store.get_calibration_examples("JD A")
    assert got == [{"resume_text": "resume 1", "decision": "advance"}]


def test_calibration_is_capped_per_decision(temp_db):
    for i in range(5):
        feedback_store.save_feedback("JD", f"adv {i}", "advance")
        feedback_store.save_feedback("JD", f"rej {i}", "reject")
    got = feedback_store.get_calibration_examples("JD", limit_per_decision=2)
    assert sum(g["decision"] == "advance" for g in got) == 2
    assert sum(g["decision"] == "reject" for g in got) == 2
