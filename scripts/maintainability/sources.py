"""Read working files and historical blobs without checking out or running base code."""

import subprocess
import tomllib
from fnmatch import fnmatchcase
from pathlib import Path


def config(path=Path("maintainability.toml")):
    data = tomllib.loads(path.read_text(encoding="utf8"))
    for key in (
        "python",
        "typescript",
        "python_test",
        "typescript_test",
        "function",
        "component",
        "hook",
        "test_function",
        "complexity",
    ):
        a, b, c = data["limits"][key]
        if not (0 < a < b < c):
            raise ValueError(f"Invalid limits for {key}")
    for key in (
        "file_lines",
        "file_percent",
        "function_lines",
        "function_percent",
        "complexity",
    ):
        if data["growth"][key] <= 0:
            raise ValueError(f"Invalid growth for {key}")
    return data


def category(path, sources):
    if not any(path.startswith(root + "/") for root in sources["roots"]) or any(
        fnmatchcase(path, p) for p in sources["exclude"]
    ):
        return None
    if path.endswith(".py"):
        return "python_test" if path.startswith("tests/") else "python"
    if path.endswith((".ts", ".tsx")):
        return (
            "typescript_test"
            if path.endswith((".test.ts", ".test.tsx", ".spec.ts", ".spec.tsx"))
            else "typescript"
        )
    return None


def git(*args, stdin=None):
    return subprocess.run(
        ["git", *args], input=stdin, stdout=subprocess.PIPE, check=True
    ).stdout


def historical(base, paths):
    if not paths:
        return {}
    # NUL-delimited input also accommodates filenames containing whitespace.
    request = b"".join(f"{base}:{path}\0".encode() for path in paths)
    blobs = git("cat-file", "--batch", "-z", stdin=request)
    result = {}
    cursor = 0
    for path in paths:
        end = blobs.index(b"\n", cursor)
        size = int(blobs[cursor:end].split()[-1])
        cursor = end + 1
        result[path] = blobs[cursor : cursor + size].decode()
        cursor += size + 1
    return result


def snapshots(sources, ref):
    base = None
    old = []
    renames = {}
    if ref:
        base = git("merge-base", "HEAD", ref).decode().strip()
        tokens = iter(
            git("diff", "--name-status", "-z", "-M", base, "--")
            .decode()
            .split("\0")[:-1]
        )
        paths = set()
        for status in tokens:
            path = next(tokens)
            target = next(tokens) if status.startswith("R") else path
            if status != "A" and category(path, sources):
                old.append(path)
                if path != target:
                    renames[path] = target
            if status != "D":
                paths.add(target)
        paths.update(
            git("ls-files", "--others", "--exclude-standard", "-z").decode().split("\0")
        )
    else:
        paths = set(
            git(
                "ls-files",
                "--cached",
                "--others",
                "--exclude-standard",
                "-z",
                "--",
                *sources["roots"],
            )
            .decode()
            .split("\0")
        )
    current = {
        p: Path(p).read_text(encoding="utf8")
        for p in sorted(paths)
        if category(p, sources) and not Path(p).is_symlink() and Path(p).is_file()
    }
    return base, historical(base, old), current, renames
