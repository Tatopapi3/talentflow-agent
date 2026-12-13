"""Run the live eval suite (test_tools.py) and append a structured record to
evals/history.jsonl, so quality and cost over time are a file you can diff
rather than something you remember.

    python scripts/run_evals.py

This calls the real model and costs real money: it is never run by the
normal CI job. Use the manual "Live evals" GitHub Actions workflow, or run
it locally with ANTHROPIC_API_KEY set. Exits non-zero if any case fails.
"""
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HISTORY = ROOT / "evals" / "history.jsonl"
RULE = "=" * 80


def parse_eval_output(text: str) -> list[dict]:
    """Pull (case name, PASS/FAIL, issues) out of test_tools.py's output:
    a name framed by two rules, then PASS or 'FAIL (n issue(s)):' and the
    indented issue lines."""
    lines = text.splitlines()
    cases: list[dict] = []
    i = 0
    while i < len(lines) - 2:
        if lines[i] == RULE and lines[i + 1] and lines[i + 1] != RULE and lines[i + 2] == RULE:
            name = lines[i + 1].strip()
            status, issues = None, []
            j = i + 3
            while j < len(lines) and lines[j] != RULE:
                line = lines[j]
                if status is None and line.startswith("PASS"):
                    status = "pass"
                elif status is None and line.startswith("FAIL"):
                    status = "fail"
                elif status == "fail" and line.startswith("  - "):
                    issues.append(line[4:].strip())
                j += 1
            if status:
                cases.append({"name": name, "status": status, "issues": issues})
            i = j
        else:
            i += 1
    return cases


def git_sha() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    except OSError:
        return ""


def main() -> int:
    start = time.monotonic()
    proc = subprocess.run([sys.executable, "test_tools.py"], cwd=ROOT, capture_output=True, text=True)
    elapsed = time.monotonic() - start
    sys.stdout.write(proc.stdout)
    sys.stderr.write(proc.stderr)

    cases = parse_eval_output(proc.stdout)
    record = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_sha": git_sha(),
        "duration_seconds": round(elapsed, 1),
        "passed": sum(c["status"] == "pass" for c in cases),
        "failed": sum(c["status"] == "fail" for c in cases),
        "exit_code": proc.returncode,
        "cases": cases,
    }
    HISTORY.parent.mkdir(exist_ok=True)
    with open(HISTORY, "a") as f:
        f.write(json.dumps(record) + "\n")
    print(f"\nEval run recorded: {record['passed']} passed, {record['failed']} failed -> {HISTORY.relative_to(ROOT)}")
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
