"""Print a cost / latency / reliability summary from the usage log.

    python scripts/usage_report.py                  # ./usage_log.jsonl
    python scripts/usage_report.py path/to/log.jsonl
    python scripts/usage_report.py --json

On Vercel the log lives in the function logs instead of a file. Export them
(`vercel logs <url> --json`), keep the lines that start with `USAGE `, strip
that prefix, and point this at the result.
"""
import argparse
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("ANTHROPIC_API_KEY", "report-only")  # importing metering needs no real key
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import metering  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("path", nargs="?", default=str(metering.USAGE_LOG_PATH))
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    args = parser.parse_args()

    events = metering.read_events(Path(args.path))
    summary = metering.summarize(events)

    if args.json:
        print(json.dumps(summary, indent=2))
        return 0
    if not events:
        print(f"No usage events found in {args.path}")
        return 0

    print(f"Screenings:      {summary['screenings']}  (errors: {summary['errors']}, {summary['error_rate']:.1%})")
    print(f"Visitor-days:    {summary['visitor_days']}  (distinct anonymous visitors per day, summed)")
    print(f"Total cost:      ${summary['total_cost_usd']:.4f}")
    print(f"Average cost:    ${summary['avg_cost_usd']:.4f} per screening")
    print(f"Latency:         p50 {summary['latency_p50_seconds']}s   p95 {summary['latency_p95_seconds']}s")
    print(f"Fallback calls:  {summary['fallback_calls']}")
    print(f"Verdicts:        {summary['verdicts']}")
    print("By model:")
    for model, row in summary["by_model"].items():
        print(f"  {model:32} {row['count']:5}  ${row['cost_usd']:.4f}")
    print("By day:")
    for day, row in summary["by_day"].items():
        print(f"  {day}  {row['count']:5}  ${row['cost_usd']:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
