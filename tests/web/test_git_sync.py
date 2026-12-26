from __future__ import annotations

import os
from pathlib import Path

import pytest

from pbi_agent.web.git_actions import available_undo, commit_files, undo_last_action
from pbi_agent.web.git_branches import (
    create_branch,
    delete_merged_branches,
    list_branches,
    move_to_branch,
    switch_branch,
)
from pbi_agent.web.git_files import workspace_git_status
from pbi_agent.web.git_history import workspace_git_history
from pbi_agent.web.git_repository import GitActionError
from pbi_agent.web.git_sync import get_commits, push, sync_state

from .git_helpers import add_hook, commit, git, write_identity

NINE = "".join(f"{number}\n" for number in range(1, 10))


@pytest.fixture(autouse=True)
def _identity(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    write_identity(tmp_path / "gitconfig")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "work"
    root.mkdir()
    git(root, "init", "-q")
    commit(root, "First", a_txt=NINE, b_txt="one\n")
    return root


@pytest.fixture
def server(repo: Path, tmp_path: Path) -> Path:
    bare = tmp_path / "server.git"
    git(tmp_path, "clone", "-q", "--bare", str(repo), str(bare))
    git(repo, "remote", "add", "origin", str(bare))
    git(repo, "fetch", "-q")
    git(repo, "branch", "-q", "--set-upstream-to=origin/main", "main")
    git(repo, "remote", "set-head", "origin", "--auto")
    return bare


@pytest.fixture
def colleague(server: Path, tmp_path: Path) -> Path:
    root = tmp_path / "colleague"
    git(tmp_path, "clone", "-q", str(server), str(root))
    return root


def branch(root: Path) -> str:
    return git(root, "branch", "--show-current").strip()


def titles(root: Path) -> list[str]:
    return [item.title for item in workspace_git_history(root).commits]


def statuses(root: Path) -> dict[str, str]:
    return dict(workspace_git_status(root).statuses)


def test_a_new_branch_takes_changed_files_along(repo: Path) -> None:
    (repo / "b.txt").write_text("two\n")
    create_branch(repo, "feat/x")
    assert branch(repo) == "feat/x"
    assert statuses(repo) == {"b.txt": "M"}
    commit_files(repo, ["b.txt"], "Second")

    # From the main branch, although this one is ahead of it.
    create_branch(repo, "other", start="main")
    assert titles(repo) == ["First"]
    for name in ("a b", "-x", "@", "feat/x"):
        with pytest.raises(GitActionError):
            create_branch(repo, name)


def test_clashing_files_wait_on_their_branch(repo: Path) -> None:
    create_branch(repo, "side")
    commit(repo, "Side", b_txt="side\n", c_txt="side\n")
    switch_branch(repo, "main")
    (repo / "b.txt").write_text("mine\n")
    (repo / "c.txt").write_text("mine\n")
    (repo / "a.txt").write_text(NINE + "10\n")

    with pytest.raises(GitActionError) as caught:
        switch_branch(repo, "side")
    assert caught.value.reason == "clash"
    assert caught.value.files == ["b.txt", "c.txt"]
    assert branch(repo) == "main"

    assert switch_branch(repo, "side", leave_files=True) is None
    assert statuses(repo) == {} and (repo / "b.txt").read_text() == "side\n"
    waiting = {item.name: item.waiting for item in list_branches(repo).branches}
    assert waiting == {"main": True, "side": False}

    assert switch_branch(repo, "main") is None
    assert statuses(repo) == {"a.txt": "M", "b.txt": "M", "c.txt": "?"}
    assert (repo / "b.txt").read_text() == "mine\n"
    assert git(repo, "stash", "list") == ""


def test_waiting_files_stay_safe_when_they_do_not_fit(repo: Path) -> None:
    create_branch(repo, "side")
    switch_branch(repo, "main")
    (repo / "b.txt").write_text("mine\n")
    switch_branch(repo, "side", leave_files=True)
    git(repo, "worktree", "add", "-q", "../second", "main")
    commit(repo.parent / "second", "Moved on", b_txt="theirs\n")
    git(repo, "worktree", "remove", "../second")

    note = switch_branch(repo, "main")
    assert note is not None and "stash@{0}" in note
    assert statuses(repo) == {}
    assert "b.txt" in git(repo, "stash", "show", "--name-only", "stash@{0}")


def test_a_branch_open_elsewhere_is_refused(repo: Path) -> None:
    git(repo, "worktree", "add", "-q", "-b", "busy", "../second")
    with pytest.raises(GitActionError, match="busy is open in"):
        switch_branch(repo, "busy")
    listed = {item.name: item.folder for item in list_branches(repo).branches}
    assert listed["busy"] is not None and listed["main"] is None


def test_branches_of_the_server_can_be_opened(repo: Path, colleague: Path) -> None:
    create_branch(colleague, "theirs")
    commit(colleague, "Theirs", d_txt="new\n")
    push(colleague)
    git(repo, "fetch", "-q")
    listed = list_branches(repo)
    assert listed.main == "main"
    assert [(item.name, item.remote) for item in listed.branches] == [
        ("main", None),
        ("theirs", "origin"),
    ]
    switch_branch(repo, "theirs")
    assert titles(repo) == ["Theirs", "First"]
    assert sync_state(repo).ahead == 0


def test_merged_branches_can_go(repo: Path) -> None:
    create_branch(repo, "done")
    commit(repo, "Done", b_txt="two\n")
    switch_branch(repo, "main")
    create_branch(repo, "open")
    commit(repo, "Open", c_txt="c\n")
    switch_branch(repo, "main")
    git(repo, "merge", "-q", "done")
    commit(repo, "Later", d_txt="d\n")
    create_branch(repo, "just-started")
    assert [item.name for item in list_branches(repo).branches if item.merged] == [
        "done"
    ]
    assert delete_merged_branches(repo) == 1
    assert git(repo, "branch", "--format=%(refname:short)").split() == [
        "just-started",
        "main",
        "open",
    ]


def test_push_sets_the_upstream_and_returns_the_page_of_the_server(
    repo: Path, server: Path
) -> None:
    add_hook(server, "post-receive", "echo 'Create one: https://git.example.com/new'")
    create_branch(repo, "feat")
    assert sync_state(repo).ahead == 0
    commit(repo, "Second", b_txt="two\n")
    state = sync_state(repo)
    assert (state.remote, state.ahead, state.behind) == ("origin", 1, 0)
    if os.name != "nt":
        assert push(repo).link == "https://git.example.com/new"
    else:
        push(repo)
    assert sync_state(repo).ahead == 0
    assert git(repo, "rev-parse", "--abbrev-ref", "feat@{upstream}") == "origin/feat\n"
    assert git(server, "log", "-1", "--format=%s", "feat") == "Second\n"


def test_a_branch_started_from_the_server_is_not_pushed_over_main(
    repo: Path, server: Path
) -> None:
    git(repo, "switch", "-qc", "feat", "--track", "origin/main")
    commit(repo, "Second", b_txt="two\n")
    push(repo)
    assert git(server, "log", "-1", "--format=%s", "main") == "First\n"
    assert git(server, "log", "-1", "--format=%s", "feat") == "Second\n"
    assert sync_state(repo).ahead == 0


def test_a_fork_gets_from_one_remote_and_pushes_to_another(
    repo: Path, server: Path, colleague: Path, tmp_path: Path
) -> None:
    del server
    git(tmp_path, "init", "-q", "--bare", "fork.git")
    git(repo, "remote", "rename", "origin", "upstream")
    git(repo, "remote", "add", "origin", str(tmp_path / "fork.git"))
    git(repo, "config", "remote.pushDefault", "origin")
    commit(repo, "Mine", b_txt="two\n")
    push(repo)
    assert git(tmp_path / "fork.git", "log", "-1", "--format=%s", "main") == "Mine\n"
    commit(colleague, "Theirs", c_txt="c\n")
    git(colleague, "push", "-q")
    assert get_commits(repo) == 1
    assert "Theirs" in titles(repo)
    state = sync_state(repo)
    assert (state.remote, state.ahead) == ("origin", 2)


def test_a_push_that_comes_too_late_names_the_way_out(
    repo: Path, colleague: Path
) -> None:
    commit(colleague, "Theirs", c_txt="c\n")
    git(colleague, "push", "-q")
    commit(repo, "Mine", b_txt="two\n")
    with pytest.raises(GitActionError, match="newer commits on main") as caught:
        push(repo)
    assert caught.value.reason == "behind"

    (repo / "a.txt").write_text(NINE + "10\n")
    assert get_commits(repo) == 1
    assert titles(repo)[0].startswith("Merge remote-tracking branch 'origin/main'")
    assert statuses(repo) == {"a.txt": "M"}
    undo = available_undo(repo)
    assert undo is not None and undo.kind == "update"
    undo_last_action(repo)
    assert titles(repo) == ["Mine", "First"]
    assert statuses(repo) == {"a.txt": "M"} and not (repo / "c.txt").exists()

    git(repo, "config", "pull.rebase", "true")
    get_commits(repo)
    assert titles(repo) == ["Mine", "Theirs", "First"]
    push(repo)


@pytest.mark.skipif(os.name == "nt", reason="Hooks are shell scripts.")
def test_a_protected_branch_leads_to_a_new_one(repo: Path, server: Path) -> None:
    add_hook(server, "update", '[ "$1" = refs/heads/main ] && exit 1; exit 0')
    commit(repo, "Mine", b_txt="two\n")
    (repo / "a.txt").write_text(NINE + "10\n")
    with pytest.raises(GitActionError, match="does not accept") as caught:
        push(repo)
    assert caught.value.reason == "refused"

    move_to_branch(repo, "mine")
    assert branch(repo) == "mine" and titles(repo) == ["Mine", "First"]
    assert git(repo, "log", "--format=%s", "main") == "First\n"
    assert statuses(repo) == {"a.txt": "M"}
    push(repo)


@pytest.mark.skipif(os.name == "nt", reason="Hooks are shell scripts.")
def test_a_pre_push_hook_can_refuse(repo: Path, server: Path) -> None:
    del server
    add_hook(repo / ".git", "pre-push", "echo tests failed; exit 1")
    commit(repo, "Mine", b_txt="two\n")
    with pytest.raises(GitActionError, match="pre-push hook refused") as caught:
        push(repo)
    assert "tests failed" in caught.value.output


def test_new_commits_never_touch_unfinished_work(repo: Path, colleague: Path) -> None:
    commit(colleague, "Theirs", b_txt="theirs\n", c_txt="c\n")
    git(colleague, "push", "-q")
    (repo / "b.txt").write_text("mine\n")
    with pytest.raises(GitActionError) as caught:
        get_commits(repo)
    assert (caught.value.reason, caught.value.files) == ("clash", ["b.txt"])
    assert (repo / "b.txt").read_text() == "mine\n"
    assert sync_state(repo).behind == 1

    commit_files(repo, ["b.txt"], "Mine")
    with pytest.raises(GitActionError) as caught:
        get_commits(repo)
    assert (caught.value.reason, caught.value.files) == ("conflict", ["b.txt"])
    assert titles(repo) == ["Mine", "First"] and statuses(repo) == {}


def test_a_branch_catches_up_with_main(repo: Path, colleague: Path) -> None:
    create_branch(repo, "feat")
    commit(repo, "Mine", b_txt="two\n")
    commit(colleague, "Theirs", c_txt="c\n")
    git(colleague, "push", "-q")
    assert get_commits(repo, "main") == 1
    assert (repo / "c.txt").exists()
    assert sync_state(repo).main_behind == 0
    assert get_commits(repo, "main") == 0
    with pytest.raises(GitActionError, match="does not have this branch"):
        get_commits(repo)


def test_a_server_out_of_reach_or_locked_is_named(repo: Path, tmp_path: Path) -> None:
    commit(repo, "Mine", b_txt="two\n")
    with pytest.raises(GitActionError, match="no server"):
        push(repo)
    git(repo, "remote", "add", "origin", str(tmp_path / "gone.git"))
    with pytest.raises(GitActionError, match="could not be reached") as caught:
        push(repo)
    assert caught.value.reason is None and caught.value.output

    ssh = tmp_path / "ssh"
    ssh.write_text(
        "#!/bin/sh\necho 'git@host: Permission denied (publickey).' >&2\nexit 255\n"
    )
    ssh.chmod(0o755)
    git(repo, "config", "core.sshCommand", str(ssh))
    git(repo, "remote", "set-url", "origin", "git@host:team/app.git")
    if os.name != "nt":
        with pytest.raises(GitActionError, match="sign in") as caught:
            push(repo)
        assert caught.value.reason == "auth"


def test_undo_stays_on_the_branch_of_the_action(repo: Path) -> None:
    (repo / "b.txt").write_text("two\n")
    commit_files(repo, ["b.txt"], "Second")
    create_branch(repo, "other")
    assert available_undo(repo) is None
    switch_branch(repo, "main")
    assert available_undo(repo) is not None


def test_branches_work_before_the_first_commit(tmp_path: Path) -> None:
    root = tmp_path / "fresh"
    root.mkdir()
    git(root, "init", "-q")
    (root / "a.txt").write_text("a\n")
    create_branch(root, "start")
    assert branch(root) == "start"
    assert list_branches(root).branches == []
    assert sync_state(root).branch == "start"


def test_a_push_leads_to_what_is_new_on_the_server(repo: Path, server: Path) -> None:
    home = "https://github.com/team/app"
    git(repo, "remote", "set-url", "--push", "origin", str(server))
    git(repo, "remote", "set-url", "origin", "git@github.com:team/app.git")
    git(repo, "switch", "-qc", "feat/x")
    assert sync_state(repo).page is None
    commit(repo, "First", a_txt="1\n")
    pushed = push(repo)
    assert (pushed.page, pushed.count) == (f"{home}/tree/feat/x", None)
    assert sync_state(repo).page == f"{home}/tree/feat/x"

    commit(repo, "Second", a_txt="2\n")
    head = git(repo, "rev-parse", "HEAD").strip()
    pushed = push(repo)
    assert (pushed.page, pushed.count) == (f"{home}/commit/{head}", 1)

    commit(repo, "Third", a_txt="3\n")
    commit(repo, "Fourth", a_txt="4\n")
    latest = git(repo, "rev-parse", "HEAD").strip()
    pushed = push(repo)
    assert (pushed.page, pushed.count) == (f"{home}/compare/{head}...{latest}", 2)
