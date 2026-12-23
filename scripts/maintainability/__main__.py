import argparse
import io
import os
import sys
from collections import Counter
from pathlib import Path

from .comparison import compare
from .metrics import measure
from .reporting import render
from .sources import config, snapshots


def main():
    parser = argparse.ArgumentParser(description="Source maintainability metrics")
    parser.add_argument(
        "--base", help="Only changes since the merge base with this ref"
    )
    parser.add_argument(
        "--format", choices=("terminal", "markdown", "json"), default="terminal"
    )
    parser.add_argument("--limit", type=int, default=30)
    parser.add_argument(
        "--ci",
        action="store_true",
        help="Use QUALITY_BASE, write the Actions summary and fail on critical findings",
    )
    args = parser.parse_args()
    # Redirected output on Windows defaults to a legacy code page without arrows.
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf8")
    settings = config()
    sources = settings["sources"]
    ref = args.base or (os.getenv("QUALITY_BASE") if args.ci else None)
    if ref == "0" * 40:
        ref = None
    base, old, new, renames = snapshots(sources, ref)
    findings = compare(
        measure(old, sources), measure(new, sources), renames, settings, bool(base)
    )
    blocked = args.ci and any(row["severity"] == "critical" for row in findings)
    if blocked:
        # Show blockers first even when the summary is truncated.
        findings.sort(key=lambda row: row["severity"] != "critical")
    report = {
        "gate": ("failed" if blocked else "passed") if args.ci else "advisory",
        "base": base,
        "files": len(set(new) | {renames.get(p, p) for p in old}),
        "by_status": dict(Counter(row["status"] for row in findings)),
        "findings": findings,
    }
    print(render(report, args.format, args.limit))
    if args.ci and (summary := os.getenv("GITHUB_STEP_SUMMARY")):
        with Path(summary).open("a", encoding="utf8") as out:
            print(render(report, "markdown", args.limit), file=out)
    if blocked:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
