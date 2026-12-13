"""The eval-output parser and the usage report CLI. Offline."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import run_evals  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RULE = "=" * 80

SAMPLE_OUTPUT = f"""{RULE}
1 - Golden (normal)
{RULE}
PASS

{RULE}
2 - Terminology mismatch
{RULE}
FAIL (2 issue(s)):
  - expected verdict ambiguous, got advance
  - missing evidence quote

{RULE}
7 - Human checkpoint before reject
{RULE}
PASS

{RULE}
SUMMARY
{RULE}
"""


def test_parse_eval_output():
    cases = run_evals.parse_eval_output(SAMPLE_OUTPUT)
    assert [(c["name"], c["status"]) for c in cases] == [
        ("1 - Golden (normal)", "pass"),
        ("2 - Terminology mismatch", "fail"),
        ("7 - Human checkpoint before reject", "pass"),
    ]
    assert cases[1]["issues"] == ["expected verdict ambiguous, got advance", "missing evidence quote"]


def test_parse_eval_output_on_empty_text():
    assert run_evals.parse_eval_output("") == []


def test_usage_report_cli(tmp_path):
    log = tmp_path / "u.jsonl"
    log.write_text(
        json.dumps({"ts": "2026-12-01T10:00:00+00:00", "status": "ok", "verdict": "advance", "model": "claude-sonnet-5", "cost_usd": 0.02, "latency_seconds": 5.0}) + "\n"
    )
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "usage_report.py"), str(log), "--json"], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout)["screenings"] == 1
