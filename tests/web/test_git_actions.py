from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from pbi_agent.web.git_actions import (
    available_undo,
    commit_files,
    discard_changes,
    start_repository,
    take_back_commit,
    undo_last_action,
)
from pbi_agent.web.git_files import workspace_git_changes, workspace_git_status
from pbi_agent.web.git_history import (
    commit_changes,
    commit_diff,
    workspace_git_history,
)
from pbi_agent.web.git_repository import GitActionError

from .git_helpers import add_hook, git, write_identity


@pytest.fixture(autouse=True)
def _identity(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    config = tmp_path / "gitconfig"
    write_identity(config)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "work"
    root.mkdir()
    git(root, "init", "-q")
    (root / "a.txt").write_text("one\n")
    (root / "b.txt").write_text("one\n")
    (root / "old.txt").write_text("a long enough text\nto follow a rename\n")
    git(root, "add", ".")
    git(root, "commit", "-qm", "First")
    return root


def statuses(root: Path) -> dict[str, str]:
    return dict(workspace_git_status(root).statuses)


def titles(root: Path) -> list[str]:
    return [commit.title for commit in workspace_git_history(root).commits]


def test_commit_takes_only_the_chosen_files_and_keeps_the_staging_area(
    repo: Path,
) -> None:
    (repo / "a.txt").write_text("two\n")
    (repo / "b.txt").write_text("two\n")
    git(repo, "add", "b.txt")
    (repo / "new [1].txt").write_text("new\n")
    (repo / "other.txt").write_text("other\n")

    commit = commit_files(repo, ["a.txt", "new [1].txt"], "Change a\n\nBecause.\n")

    assert commit.title == "Change a"
    assert git(repo, "log", "-1", "--format=%B").strip() == "Change a\n\nBecause."
    assert [item.path for item in commit_changes(repo, commit.id)] == [
        "a.txt",
        "new [1].txt",
    ]
    assert git(repo, "status", "--porcelain") == "M  b.txt\n?? other.txt\n"


def test_commit_follows_renames_and_deletions(repo: Path) -> None:
    git(repo, "mv", "old.txt", "moved.txt")
    (repo / "a.txt").unlink()
    commit = commit_files(repo, ["moved.txt", "a.txt"], "Move")
    assert statuses(repo) == {}
    assert {
        (item.status, item.path, item.old_path)
        for item in commit_changes(repo, commit.id)
    } == {
        ("R", "moved.txt", "old.txt"),
        ("D", "a.txt", None),
    }


def test_undo_commit_brings_back_changes_and_message(repo: Path) -> None:
    (repo / "a.txt").write_text("two\n")
    (repo / "new.txt").write_text("new\n")
    commit_files(repo, ["a.txt", "new.txt"], "Second\n\nWhy")
    undo = available_undo(repo)
    assert undo is not None and (undo.kind, undo.title) == ("commit", "Second")

    assert undo_last_action(repo).message == "Second\n\nWhy"
    assert titles(repo) == ["First"]
    assert git(repo, "status", "--porcelain") == " M a.txt\n?? new.txt\n"
    assert available_undo(repo) is None
    with pytest.raises(GitActionError, match="nothing to undo"):
        undo_last_action(repo)


def test_the_first_commit_can_be_made_and_undone(tmp_path: Path) -> None:
    root = tmp_path / "fresh"
    root.mkdir()
    start_repository(root)
    assert "node_modules/" in (root / ".gitignore").read_text()
    (root / "a.txt").write_text("one\n")
    commit = commit_files(root, ["a.txt", ".gitignore"], "Start")
    assert [item.path for item in commit_changes(root, commit.id)] == [
        ".gitignore",
        "a.txt",
    ]
    undo_last_action(root)
    assert titles(root) == []
    assert statuses(root) == {".gitignore": "?", "a.txt": "?"}
    with pytest.raises(GitActionError, match="in a repository already"):
        start_repository(root)


def test_a_home_folder_never_becomes_a_repository(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    with pytest.raises(GitActionError, match="project folder"):
        start_repository(tmp_path)


def test_take_back_keeps_the_files_and_can_be_undone(repo: Path) -> None:
    (repo / "a.txt").write_text("two\n")
    git(repo, "commit", "-qam", "Made in a terminal\n\nWith a reason")
    (repo / "b.txt").write_text("two\n")

    assert take_back_commit(repo) == "Made in a terminal\n\nWith a reason"
    assert titles(repo) == ["First"]
    assert git(repo, "status", "--porcelain") == " M a.txt\n M b.txt\n"

    undo_last_action(repo)
    assert titles(repo) == ["Made in a terminal", "First"]
    assert statuses(repo) == {"b.txt": "M"}


def test_discard_restores_and_deletes_and_can_be_undone(repo: Path) -> None:
    (repo / "a.txt").write_text("two\n")
    (repo / "b.txt").unlink()
    (repo / "deep" / "er").mkdir(parents=True)
    (repo / "deep" / "er" / "new.txt").write_text("new\n")
    git(repo, "mv", "old.txt", "moved.txt")
    before = statuses(repo)

    discard_changes(repo, list(before))
    assert statuses(repo) == {}
    assert (repo / "a.txt").read_text() == "one\n"
    assert not (repo / "deep").exists()
    assert (repo / "old.txt").exists() and not (repo / "moved.txt").exists()

    undo_last_action(repo)
    assert (repo / "a.txt").read_text() == "two\n"
    assert (repo / "deep" / "er" / "new.txt").read_text() == "new\n"
    assert not (repo / "b.txt").exists() and not (repo / "old.txt").exists()
    assert (repo / "moved.txt").exists()


def test_undo_never_overwrites_later_work(repo: Path) -> None:
    (repo / "a.txt").write_text("two\n")
    discard_changes(repo, ["a.txt"])
    (repo / "a.txt").write_text("three\n")
    with pytest.raises(GitActionError, match="changed since"):
        undo_last_action(repo)
    assert (repo / "a.txt").read_text() == "three\n"

    commit_files(repo, ["a.txt"], "Second")
    (repo / "b.txt").write_text("two\n")
    git(repo, "commit", "-qam", "Third")
    assert available_undo(repo) is None


def test_undo_is_invisible_in_the_history(repo: Path) -> None:
    (repo / "a.txt").write_text("two\n")
    discard_changes(repo, ["a.txt"])
    assert git(repo, "log", "--all", "--format=%s") == "First\n"
    assert not list((repo / ".git").glob("pbi-agent-*"))


@pytest.mark.skipif(os.name == "nt", reason="Hooks are shell scripts.")
def test_a_hook_that_refuses_leaves_everything_as_it_was(repo: Path) -> None:
    add_hook(
        repo / ".git",
        "commit-msg",
        "printf '\\033[31mno ticket\\033[0m\\n' >&2; exit 1",
    )
    (repo / "a.txt").write_text("two\n")
    (repo / "new.txt").write_text("new\n")
    before = git(repo, "status", "--porcelain")
    with pytest.raises(GitActionError, match="commit-msg hook refused") as caught:
        commit_files(repo, ["a.txt", "new.txt"], "Second")
    assert (caught.value.hook, caught.value.output) == ("commit-msg", "no ticket")
    assert git(repo, "status", "--porcelain") == before
    assert titles(repo) == ["First"]


@pytest.mark.skipif(os.name == "nt", reason="Hooks are shell scripts.")
def test_a_hook_may_format_the_committed_files(repo: Path) -> None:
    add_hook(repo / ".git", "pre-commit", "echo formatted > a.txt; git add a.txt")
    (repo / "a.txt").write_text("two\n")
    commit_files(repo, ["a.txt"], "Second")
    assert statuses(repo) == {}
    assert git(repo, "show", "HEAD:a.txt") == "formatted\n"
    undo_last_action(repo)
    assert (repo / "a.txt").read_text() == "two\n"
    assert statuses(repo) == {"a.txt": "M"}


def test_published_commits_stay(repo: Path, tmp_path: Path) -> None:
    git(tmp_path, "init", "-q", "--bare", "server.git")
    git(repo, "remote", "add", "origin", str(tmp_path / "server.git"))
    (repo / "a.txt").write_text("two\n")
    commit_files(repo, ["a.txt"], "Second")
    history = workspace_git_history(repo)
    assert history.has_server and [item.local for item in history.commits] == [
        True,
        True,
    ]
    git(repo, "push", "-q", "origin", "main")
    assert [item.local for item in workspace_git_history(repo).commits] == [
        False,
        False,
    ]
    assert available_undo(repo) is None
    with pytest.raises(GitActionError, match="on a server"):
        take_back_commit(repo)


def test_nothing_happens_during_a_merge_or_with_unknown_files(repo: Path) -> None:
    with pytest.raises(GitActionError, match="changed in the meantime"):
        discard_changes(repo, ["../outside.txt"])
    git(repo, "switch", "-qc", "side")
    (repo / "a.txt").write_text("side\n")
    git(repo, "commit", "-qam", "Side")
    git(repo, "switch", "-q", "main")
    (repo / "a.txt").write_text("main\n")
    git(repo, "commit", "-qam", "Main")
    subprocess.run(["git", "merge", "side"], cwd=repo, capture_output=True, check=False)
    assert workspace_git_history(repo).pending == "merge"
    with pytest.raises(GitActionError, match="merge is not finished"):
        commit_files(repo, ["a.txt"], "Merge")


def test_a_workspace_inside_a_repository_touches_only_its_own_files(
    repo: Path,
) -> None:
    app = repo / "apps" / "web"
    app.mkdir(parents=True)
    (app / "page.ts").write_text("one\n")
    (repo / "a.txt").write_text("two\n")
    commit = commit_files(app, ["page.ts"], "Page")
    assert [item.path for item in commit_changes(app, commit.id)] == ["page.ts"]
    diff = commit_diff(app, commit.id, "page.ts")
    assert diff.complete and diff.diff is not None and "+one" in diff.diff
    assert statuses(repo) == {"a.txt": "M"}

    undo_last_action(app)
    discard_changes(app, ["page.ts"])
    # The workspace itself stays, although it is empty now.
    assert app.is_dir() and not (app / "page.ts").exists()
    undo_last_action(app)
    assert (app / "page.ts").read_text() == "one\n"


def test_risky_new_files_are_marked(repo: Path) -> None:
    for name in (".env", ".env.example", "server.key", "notes.txt"):
        (repo / name).write_text("x\n")
    cautions = {item.path: item.caution for item in workspace_git_changes(repo)}
    assert cautions == {
        ".env": "secret",
        ".env.example": None,
        "server.key": "secret",
        "notes.txt": None,
    }


def test_a_commit_can_start_its_branch(repo: Path) -> None:
    git(repo, "switch", "-q", "--detach")
    before = git(repo, "rev-parse", "HEAD")
    # Hooks that read the name of the branch see the new one.
    hook = 'test "$(git branch --show-current)" = "fix/a" || exit 1'
    add_hook(repo / ".git", "pre-commit", hook)
    (repo / "a.txt").write_text("two\n")
    git(repo, "add", "a.txt")
    (repo / "b.txt").write_text("two\n")

    with pytest.raises(GitActionError, match="cannot be the name"):
        commit_files(repo, ["a.txt"], "Fix a", branch="no good")
    with pytest.raises(GitActionError, match="main already"):
        commit_files(repo, ["a.txt"], "Fix a", branch="main")
    # Nothing is left of a branch whose first commit was refused.
    with pytest.raises(GitActionError, match="pre-commit hook"):
        commit_files(repo, ["a.txt"], "Fix a", branch="fix/b")
    assert git(repo, "branch", "--show-current") == ""
    assert git(repo, "branch", "--list", "fix/*") == ""

    commit_files(repo, ["a.txt"], "Fix a", branch="fix/a")
    assert git(repo, "branch", "--show-current").strip() == "fix/a"
    assert git(repo, "rev-parse", "main") == before
    assert statuses(repo) == {"b.txt": "M"}

    # Undo also takes the branch away.
    assert undo_last_action(repo).branch == "fix/a"
    assert git(repo, "branch", "--show-current") == ""
    assert git(repo, "rev-parse", "HEAD") == before
    assert git(repo, "branch", "--list", "fix/*") == ""
    assert statuses(repo) == {"a.txt": "M", "b.txt": "M"}

    git(repo, "switch", "-q", "main")
    commit_files(repo, ["a.txt"], "Fix a", branch="fix/a")
    undo_last_action(repo)
    assert git(repo, "branch", "--show-current").strip() == "main"
