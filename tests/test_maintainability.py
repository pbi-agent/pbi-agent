import io
import json
import shutil
from pathlib import Path

import pytest

from scripts.maintainability.comparison import compare
from scripts.maintainability.metrics import Metric, measure
from scripts.maintainability.reporting import render
from scripts.maintainability.sources import category, config, git, snapshots


@pytest.mark.parametrize(
    "path,expected",
    [
        ("src/pbi_agent/web/static/app/app.ts", None),
        ("webapp/src/api-types.generated.ts", None),
        ("webapp/src/ui.d.ts", None),
        ("webapp/src/node_modules/x.ts", None),
        ("webapp/src/Panel.test.tsx", "typescript_test"),
        ("tests/web/test_ui.py", "python_test"),
        ("other/app.py", None),
    ],
)
def test_scope(path, expected):
    assert category(path, config()["sources"]) == expected


def test_python_metrics():
    path = "src/pbi_agent/sample.py"
    text = "class A:\n    async def work(self, x):  # noqa: C901\n        if x:\n            return x\n"
    assert list(measure({path: text}, config()["sources"])) == [
        Metric(path, "", 1, "python", 4),
        Metric(path, "A.work", 2, "function", 3),
        Metric(path, "A.work", 2, "complexity", 2),
    ]


@pytest.mark.skipif(
    not shutil.which("bun") or not Path("node_modules/eslint").exists(),
    reason="requires web development tools",
)
def test_ts_metrics():
    files = {
        "webapp/src/a.tsx": "const Panel = () => <div/>;\nfunction useStateful(x: boolean){return x?1:2}\nclass T { run() {} }",
        "webapp/src/a.test.tsx": 'describe("panel", () => { it("opens", () => {}) });',
    }
    rows = list(measure(files, config()["sources"]))
    assert {
        (m.symbol, m.kind) for m in rows if m.symbol and m.kind != "complexity"
    } == {
        ("Panel", "component"),
        ("useStateful", "hook"),
        ("T.run", "function"),
        ("panel.opens", "test_function"),
    }
    assert Metric("webapp/src/a.tsx", "useStateful", 2, "complexity", 2) in rows


@pytest.mark.parametrize(
    "kind,before,after,status",
    [
        ("python", 500, 501, "new"),
        ("python", 800, 801, "regression"),
        ("python", 900, 950, "existing"),
        ("python", 900, 990, "regression"),
        ("function", 110, 135, "regression"),
        ("complexity", 16, 18, "existing"),
        ("complexity", 16, 19, "regression"),
        ("complexity", 22, 20, "improved"),
        ("complexity", 11, 10, "resolved"),
        ("complexity", 26, None, "resolved"),
        ("complexity", None, 26, "new"),
    ],
)
def test_renamed_thresholds(kind, before, after, status):
    old = [Metric("a", "fn", 1, kind, before)] if before else []
    new = [Metric("b", "fn", 5, kind, after)] if after else []
    (row,) = compare(old, new, {"a": "b"}, config(), True)
    assert (row["status"], row["before"], row["after"]) == (status, before, after)


def test_ambiguous_names_and_output():
    item = Metric("x|y", "<fn>", 1, "complexity", 30)
    rows = compare([item, item], [item], {}, config(), True)
    assert rows[0]["status"] == "uncertain"
    report = {"base": "abc", "files": 1, "findings": rows}
    assert json.loads(render(report, "json", 0)) == report
    assert "x&#124;y:1 &lt;fn&gt;" in render(report, "markdown", 2)
    assert "uncertain: 1" in render(report, "terminal", 1)


def test_git_comparison(tmp_path, monkeypatch):
    sources = config()["sources"]
    monkeypatch.chdir(tmp_path)
    git("init", "-q")
    Path("tests").mkdir()
    a = Path("tests/old name.py")
    b = Path("tests/new.py")
    a.write_text("x=1\n")
    Path("tests/deleted.py").touch()
    git("add", ".")
    git(
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.com",
        "commit",
        "-qm",
        "base",
    )
    git("mv", str(a), str(b))
    Path("tests/deleted.py").unlink()
    Path("tests/untracked.py").touch()
    base, old, new, renames = snapshots(sources, "HEAD")
    assert base and renames == {"tests/old name.py": "tests/new.py"}
    assert old == {"tests/old name.py": "x=1\n", "tests/deleted.py": ""}
    assert new == {"tests/new.py": "x=1\n", "tests/untracked.py": ""}


def test_output_on_legacy_code_page(monkeypatch):
    from scripts.maintainability import __main__ as cli

    raw = io.BytesIO()
    monkeypatch.setattr("sys.stdout", io.TextIOWrapper(raw, encoding="cp1252"))
    monkeypatch.setattr("sys.argv", ["quality"])
    monkeypatch.setattr(cli, "snapshots", lambda *_: (None, {}, {"a.py": ""}, {}))
    monkeypatch.setattr(
        cli,
        "measure",
        lambda files, _: [Metric("a.py", "fn", 1, "complexity", 26)] if files else [],
    )
    cli.main()
    cli.sys.stdout.flush()
    assert "- → 26" in raw.getvalue().decode("utf8")


@pytest.mark.parametrize(
    "ci,before,after,gate",
    [
        (True, None, 26, "failed"),
        (True, 25, 26, "failed"),
        (True, 10, 25, "passed"),
        (True, 26, None, "passed"),
        (False, None, 26, "advisory"),
    ],
)
def test_critical_gate(monkeypatch, tmp_path, capsys, ci, before, after, gate):
    from scripts.maintainability import __main__ as cli

    def metrics(value):
        return [] if value is None else [Metric("a.py", "fn", 1, "complexity", value)]

    def snapshots(sources, ref):
        assert ref == ("HEAD" if ci else None)
        return ref, {"a.py": before}, {"a.py": after}, {}

    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setenv("QUALITY_BASE", "HEAD")
    monkeypatch.setattr(cli, "snapshots", snapshots)
    monkeypatch.setattr(cli, "measure", lambda files, sources: metrics(files["a.py"]))
    monkeypatch.setattr(
        "sys.argv",
        ["quality", "--format", "json", "--limit", "0"] + (["--ci"] if ci else []),
    )
    if gate == "failed":
        with pytest.raises(SystemExit) as exc:
            cli.main()
        assert exc.value.code == 1
    else:
        cli.main()
    assert json.loads(capsys.readouterr().out)["gate"] == gate
    if ci:
        assert f"critical gate {gate}" in summary.read_text()
    else:
        assert not summary.exists()
