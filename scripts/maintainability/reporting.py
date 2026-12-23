import html
import json
from collections import Counter

from .comparison import LEVELS, ORDER


def render(report, fmt, limit):
    if fmt == "json":
        return json.dumps(report, indent=2)
    md = fmt == "markdown"
    findings = report["findings"]
    totals = Counter(row["status"] for row in findings)
    gate = report.get("gate", "advisory")
    title = (
        "Maintainability (advisory)"
        if gate == "advisory"
        else f"Maintainability — critical gate {gate}"
    )
    lines = [
        ("## " if md else "") + title,
        "",
        f"Files: {report['files']} · Base: {report['base'] or 'full scan'}",
        "",
    ]
    lines.append(
        " · ".join(f"{name}: {totals[name]}" for name in ORDER if totals[name])
        or "No findings."
    )
    if findings:
        severity = Counter(row["severity"] for row in findings)
        lines.extend(
            [
                "",
                " · ".join(
                    f"{name}: {severity[name]}" for name in LEVELS if severity[name]
                ),
            ]
        )
        lines.extend(["", "Status | Severity | Metric | Before → After | Location"])
        if md:
            lines.append("---|---|---|---|---")
    for row in findings[:limit]:
        location = " ".join(f"{row['path']}:{row['line']} {row['symbol']}".split())[
            :180
        ]
        if md:
            location = (
                "<code>"
                + html.escape(location).replace("|", "&#124;").replace("`", "&#96;")
                + "</code>"
            )
        before, after = (
            row[k] if row[k] is not None else "-" for k in ("before", "after")
        )
        lines.append(
            f"{row['status']} | {row['severity']} | {row['kind']} | {before} → {after} | {location}"
        )
    if len(findings) > limit:
        lines.extend(
            ["", f"{len(findings) - limit} more; use --format json for all findings."]
        )
    return "\n".join(lines)
