import ast
import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from .sources import category


@dataclass(frozen=True)
class Metric:
    path: str
    symbol: str
    line: int
    kind: str
    value: int


def functions(node, scope=""):
    for child in ast.iter_child_nodes(node):
        prefix = scope
        if isinstance(child, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            name = scope + child.name
            if not isinstance(child, ast.ClassDef):
                yield name, child
            prefix = name + "."
        yield from functions(child, prefix)


def python_rows(files):
    # Batch historical and local sources alike; ignore local overrides and noqa.
    with TemporaryDirectory() as tmp:
        paths = {}
        for idx, (path, text) in enumerate(files.items()):
            target = Path(tmp) / f"{idx}.py"
            target.write_text(text, encoding="utf8")
            paths[target.name] = path
        run = subprocess.run(
            [
                "ruff",
                "check",
                "--isolated",
                "--no-cache",
                "--ignore-noqa",
                "--select",
                "C901",
                "--config",
                "lint.mccabe.max-complexity=0",
                "--output-format",
                "json",
                tmp,
            ],
            capture_output=True,
            check=False,
        )
        if run.returncode not in (0, 1):
            run.check_returncode()
        scores = {}
        for issue in json.loads(run.stdout):
            path = paths[Path(issue["filename"]).name]
            if issue["code"] != "C901":
                raise ValueError(f"{path}: {issue['message']}")
            scores[path, issue["location"]["row"]] = int(
                re.findall(r"\((\d+) >", issue["message"])[0]
            )
    for path, text in files.items():
        yield (
            path,
            [
                (
                    name,
                    node.lineno,
                    node.end_lineno or node.lineno,
                    "function",
                    scores[path, node.lineno],
                )
                for name, node in functions(ast.parse(text, filename=path))
            ],
        )


def measure(files, sources):
    py = {}
    ts = {}
    test_paths = set()
    for path, text in files.items():
        kind = category(path, sources)
        if not kind:
            continue
        if kind.endswith("_test"):
            test_paths.add(path)
        yield Metric(path, "", 1, kind, len(text.splitlines()))
        group = py if path.endswith(".py") else ts
        group[path] = text
    rows = dict(python_rows(py)) if py else {}
    if ts:
        tool = Path(__file__).with_name("typescript.mjs")
        result = subprocess.run(
            ["bun", str(tool)],
            input=json.dumps(ts).encode(),
            stdout=subprocess.PIPE,
            check=True,
        )
        rows.update(json.loads(result.stdout))
    for path, items in rows.items():
        test = path in test_paths
        for symbol, start, end, kind, complexity in items:
            yield Metric(
                path, symbol, start, "test_function" if test else kind, end - start + 1
            )
            yield Metric(path, symbol, start, "complexity", complexity)
