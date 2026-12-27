from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from pbi_agent import cli, worktrees
from pbi_agent.agent.session import SessionTurnInterrupted
from pbi_agent.config import (
    ModelProfileConfig,
    ProviderConfig,
    create_model_profile_config,
    create_provider_config,
    select_active_model_profile,
)
from pbi_agent.session_store import SCHEDULE_OWNER_CLI, ScheduleRecord, SessionStore
from pbi_agent.workspace_context import SESSION_ID_ENV

CREATE = [
    "schedules",
    "create",
    "--name",
    "Morning check",
    "--prompt",
    "Check the deps",
    "--cron",
    "0 9 * * 1-5",
]


@pytest.fixture(autouse=True)
def project(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    folder = tmp_path / "Project"
    folder.mkdir()
    monkeypatch.chdir(folder)
    monkeypatch.delenv(SESSION_ID_ENV, raising=False)
    create_provider_config(
        ProviderConfig(id="openai", name="OpenAI", kind="openai", api_key="key")
    )
    for profile_id in ("main", "fast"):
        create_model_profile_config(
            ModelProfileConfig(
                id=profile_id,
                name=profile_id,
                provider_id="openai",
                model=f"{profile_id}-model",
            )
        )
    select_active_model_profile("main")
    return folder


@pytest.fixture
def answer(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Stand in for the agent, and collect its calls."""
    calls: list[dict[str, Any]] = []

    def run(prompt, runtime, display, **kwargs):
        calls.append({"prompt": prompt, "model": runtime.settings.model, **kwargs})
        display.render_markdown("All **good**.")
        return SimpleNamespace(
            text="All **good**.",
            tool_errors=False,
            session_id=kwargs["resume_session_id"],
        )

    monkeypatch.setattr("pbi_agent.task_runner.run_single_turn_in_directory", run)
    return calls


def tasks(directory: Path | None = None) -> list[ScheduleRecord]:
    with SessionStore() as store:
        return store.list_schedules(str(directory or Path.cwd().resolve()))


def test_create_saves_a_task_for_this_workspace(capsys) -> None:
    assert cli.main([*CREATE, "--profile-id", "fast", "--max-minutes", "5"]) == 0
    output = capsys.readouterr()
    assert "Created scheduled task Morning check." in output.out
    assert "Model profile: fast" in output.out
    assert "it is not open now" in output.err
    (task,) = tasks()
    assert (task.cron, task.model_profile_id, task.max_minutes) == (
        "0 9 * * 1-5",
        "fast",
        5,
    )
    assert task.enabled and task.catch_up and task.next_run_at


def test_create_says_nothing_about_the_app_when_it_is_open(capsys) -> None:
    with SessionStore() as store:
        store.acquire_web_manager_lease(
            str(Path.cwd().resolve()), owner_id="web", stale_after_seconds=30
        )
    assert cli.main([*CREATE, "--json"]) == 0
    output = capsys.readouterr()
    assert output.err == ""
    assert json.loads(output.out)["name"] == "Morning check"


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        (["--cron", "*/2 * * * *"], "shortest interval is 5 minutes"),
        (["--profile-id", "missing"], "'missing' does not exist"),
        (["--name", " "], "Give the task a name."),
        (["--max-minutes", "0"], "from 1 to 1440"),
    ],
)
def test_create_explains_mistakes(extra: list[str], message: str, capsys) -> None:
    assert cli.main([*CREATE, *extra]) == 2
    assert message in capsys.readouterr().err
    assert tasks() == []


@pytest.mark.parametrize("explicit", [True, False])
def test_a_chat_in_a_worktree_plans_for_the_project(
    explicit: bool, monkeypatch: pytest.MonkeyPatch, project: Path
) -> None:
    folder = worktrees.WORKTREES_ROOT / "copy"
    folder.mkdir(parents=True)
    git = project / ".git" / "worktrees" / "copy"
    git.mkdir(parents=True)
    (folder / ".git").write_text(f"gitdir: {git}\n", encoding="utf-8")
    monkeypatch.chdir(folder)
    assert cli.main([*CREATE, *(["--workspace", str(folder)] if explicit else [])]) == 0
    assert [task.name for task in tasks(project.resolve())] == ["Morning check"]


def test_list_and_show(capsys, answer) -> None:
    assert cli.main(["schedules", "list"]) == 0
    assert "No scheduled tasks" in capsys.readouterr().out
    cli.main(CREATE)
    cli.main(["schedules", "run", "morning CHECK"])
    capsys.readouterr()
    assert cli.main(["schedules", "list"]) == 0
    line = capsys.readouterr().out
    assert "Morning check  [0 9 * * 1-5]  next " in line
    assert "last completed" in line
    assert cli.main(["schedules", "show", tasks()[0].schedule_id[:6]]) == 0
    shown = capsys.readouterr().out
    assert "completed" in shown
    assert "All good." in shown
    cli.main(["schedules", "list", "--json"])
    assert json.loads(capsys.readouterr().out)[0]["last_run"]["status"] == "completed"
    cli.main(["schedules", "show", "Morning check", "--json"])
    assert len(json.loads(capsys.readouterr().out)["runs"]) == 1


def test_update_changes_only_what_is_named(capsys) -> None:
    cli.main([*CREATE, "--profile-id", "fast"])
    update = ["schedules", "update", "Morning check"]
    assert cli.main([*update, "--disable"]) == 0
    assert (tasks()[0].enabled, tasks()[0].next_run_at) == (False, None)
    assert cli.main([*update, "--enable", "--profile-id", "", "--no-catch-up"]) == 0
    (task,) = tasks()
    assert task.enabled and task.next_run_at
    assert (task.model_profile_id, task.catch_up) == (None, False)
    assert task.prompt == "Check the deps"
    capsys.readouterr()
    assert cli.main(update) == 2
    assert "Say what to change" in capsys.readouterr().err


def test_a_name_that_fits_several_tasks_needs_an_id(capsys) -> None:
    cli.main(CREATE)
    cli.main(CREATE)
    capsys.readouterr()
    assert cli.main(["schedules", "delete", "Morning check"]) == 2
    assert "Several tasks" in capsys.readouterr().err
    assert cli.main(["schedules", "delete", tasks()[0].schedule_id]) == 0
    assert len(tasks()) == 1
    assert cli.main(["schedules", "delete", "nothing"]) == 2


def test_schedule_browser_approval_requires_opt_in(answer) -> None:
    assert cli.main(CREATE) == 0
    assert not tasks()[0].allow_browser_use
    for flag, expected in [
        ("--allow-browser-use", True),
        ("--no-allow-browser-use", False),
    ]:
        assert cli.main(["schedules", "update", "Morning check", flag]) == 0
        assert cli.main(["schedules", "run", "Morning check"]) == 0
        assert answer[-1]["allow_browser_use"] is expected


def test_run_saves_the_run_and_its_chat(capsys, answer) -> None:
    cli.main([*CREATE, "--profile-id", "fast", "--disabled"])
    capsys.readouterr()
    assert cli.main(["schedules", "run", "Morning check"]) == 0
    output = capsys.readouterr().out
    assert "All good." in output
    assert answer[0]["prompt"] == "Check the deps"
    assert answer[0]["model"] == "fast-model"
    assert not answer[0].get("attended")
    (task,) = tasks()
    with SessionStore() as store:
        (run,) = store.list_schedule_runs(task.schedule_id)
        assert run.session_id is not None
        session = store.get_session(run.session_id)
    assert (run.status, run.reason, run.summary) == ("completed", "manual", "All good.")
    assert f"session_id={run.session_id}" in output
    assert session is not None
    assert session.schedule_id == task.schedule_id
    assert task.next_run_at is None


def test_run_without_a_profile_uses_the_active_one(answer) -> None:
    cli.main(CREATE)
    assert cli.main(["schedules", "run", "Morning check"]) == 0
    assert answer[0]["model"] == "main-model"


@pytest.mark.parametrize(
    ("error", "code", "status"),
    [
        (RuntimeError("No credit left."), 1, "failed"),
        (SessionTurnInterrupted(), 130, "interrupted"),
        (KeyboardInterrupt(), 130, "interrupted"),
    ],
)
def test_run_saves_how_it_failed(
    monkeypatch: pytest.MonkeyPatch, error: BaseException, code: int, status: str
) -> None:
    def fail(*_args, **_kwargs):
        raise error

    monkeypatch.setattr("pbi_agent.task_runner.run_single_turn_in_directory", fail)
    cli.main(CREATE)
    assert cli.main(["schedules", "run", "Morning check"]) == code
    with SessionStore() as store:
        (run,) = store.list_schedule_runs(tasks()[0].schedule_id)
    assert run.status == status
    assert run.error


def test_run_refuses_while_the_task_works(capsys, answer) -> None:
    cli.main(CREATE)
    (task,) = tasks()
    with SessionStore() as store:
        run = store.add_schedule_run(task, owner=SCHEDULE_OWNER_CLI)
        assert run is not None
        assert cli.main(["schedules", "run", "Morning check"]) == 2
        assert cli.main(["schedules", "delete", "Morning check"]) == 2
        # A command that was killed does not block the task for good.
        long_ago = datetime.now(UTC) - timedelta(minutes=1)
        store._conn.execute(
            "UPDATE schedule_runs SET deadline_at = ?", (long_ago.isoformat(),)
        )
        store._conn.commit()
    assert cli.main(["schedules", "run", "Morning check"]) == 0
    with SessionStore() as store:
        runs = store.list_schedule_runs(task.schedule_id)
    assert [item.status for item in runs] == ["completed", "interrupted"]


def test_a_scheduled_run_cannot_plan_more_tasks(
    monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    cli.main(CREATE)
    (task,) = tasks()
    with SessionStore() as store:
        session_id = store.create_session(str(Path.cwd()), "openai", "m")
        run = store.add_schedule_run(task, owner="web")
        assert run is not None
        store.start_schedule_run(
            run.run_id, session_id=session_id, profile_id=None, model="m"
        )
    monkeypatch.setenv(SESSION_ID_ENV, session_id)
    for command in (
        CREATE,
        ["schedules", "update", "Morning check", "--disable"],
        ["schedules", "delete", "Morning check"],
        ["schedules", "run", "Morning check"],
    ):
        capsys.readouterr()
        assert cli.main(command) == 2
        assert "scheduled run cannot" in capsys.readouterr().err
    assert cli.main(["schedules", "list"]) == 0
    assert tasks() == [task]
    # The chat may plan tasks once a person goes on with it.
    with SessionStore() as store:
        store.finish_schedule_run(run.run_id, status="completed")
    assert cli.main(CREATE) == 0


def test_absolute_workspace_override(tmp_path: Path, answer, capsys) -> None:
    other = tmp_path / "Another Project"
    other.mkdir()
    option = ["--workspace", str(other)]
    assert cli.main([*CREATE, *option]) == 0
    assert tasks() == []
    (task,) = tasks(other)
    with SessionStore() as store:
        workspace = store.get_recent_workspace(task.directory)
        assert workspace and workspace.root_path == str(other)
    capsys.readouterr()
    assert cli.main(["schedules", *option, "list", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["schedule_id"] == task.schedule_id
    assert cli.main(["schedules", "run", task.schedule_id, *option]) == 0
    assert answer[0]["workspace_root"] == other
    assert cli.main(["schedules", "delete", task.schedule_id, *option]) == 0
    assert not tasks(other)


def test_workspace_must_be_absolute_and_available(tmp_path: Path) -> None:
    for path in (".", str(tmp_path / "missing")):
        assert cli.main([*CREATE, "--workspace", path]) == 2
    assert not tasks()


def test_explicit_sandbox_root_keeps_host_key(
    monkeypatch, project: Path, tmp_path: Path, capsys
) -> None:
    host = tmp_path / "Host"
    monkeypatch.setenv("PBI_AGENT_WORKSPACE_KEY", str(host))
    monkeypatch.setenv("PBI_AGENT_SANDBOX", "1")
    assert cli.main([*CREATE, "--workspace", str(project)]) == 0
    assert "open this sandbox workspace" in capsys.readouterr().err
    assert not tasks(project)
    (task,) = tasks(host)
    assert cli.main(["schedules", "show", task.schedule_id]) == 0


def test_host_creation_repairs_sandbox_registration(project: Path) -> None:
    with SessionStore() as store:
        store.record_recent_workspace(
            directory_key=str(project),
            root_path="/container",
            display_path=str(project),
            is_sandbox=True,
        )
    assert cli.main(CREATE) == 0
    with SessionStore() as store:
        workspace = store.get_recent_workspace(str(project))
        assert workspace and not workspace.is_sandbox
        assert workspace.root_path == str(project)
