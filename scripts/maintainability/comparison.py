from collections import defaultdict
from dataclasses import asdict

LEVELS = ("healthy", "review", "high", "critical")
ORDER = (
    "regression",
    "new",
    "uncertain",
    "improved",
    "resolved",
    "existing",
    "finding",
)


def significant(kind, before, after, growth):
    delta = after - before
    if kind == "complexity":
        return delta >= growth["complexity"]
    prefix = "file" if kind.startswith(("python", "typescript")) else "function"
    return (
        delta >= growth[prefix + "_lines"]
        and delta * 100 >= before * growth[prefix + "_percent"]
    )


def group(metrics, renames):
    result = defaultdict(list)
    for item in metrics:
        result[renames.get(item.path, item.path), item.symbol, item.kind].append(item)
    return result


def compare(previous, current, renames, settings, diff):
    old = group(previous, renames)
    new = group(current, {})
    findings = []
    for key in old.keys() | new.keys():
        _, symbol, kind = key
        limits = settings["limits"][kind]
        left, right = old[key], new[key]
        ambiguous = diff and (max(len(left), len(right)) > 1 or "<anonymous>" in symbol)
        for item in right or left:
            before = (
                left[0].value
                if left and not ambiguous
                else (item.value if not right else None)
            )
            after = item.value if right else None
            level = sum((after or 0) > n for n in limits)
            prior = sum((before or 0) > n for n in limits)
            if not (level or prior):
                continue
            if not diff:
                status = "finding"
            elif ambiguous:
                status = "uncertain"
            elif before is None or not prior:
                status = "new"
            elif after is None or not level:
                status = "resolved"
            elif level > prior or (
                level >= 2 and significant(kind, before, after, settings["growth"])
            ):
                status = "regression"
            elif after < before:
                status = "improved"
            else:
                status = "existing"
            findings.append(
                {
                    **asdict(item),
                    "before": before,
                    "after": after,
                    "severity": LEVELS[level],
                    "status": status,
                }
            )
    return sorted(
        findings,
        key=lambda r: (
            ORDER.index(r["status"]),
            -LEVELS.index(r["severity"]),
            -r["value"],
            r["path"],
            r["line"],
            r["kind"],
            r["symbol"],
        ),
    )
