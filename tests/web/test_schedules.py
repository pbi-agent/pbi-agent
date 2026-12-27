from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from pbi_agent.agent.session import SessionTurnInterrupted
from pbi_agent.config import (
    ModelProfileConfig,
    ProviderConfig,
    create_model_profile_config,
    create_provider_config,
    delete_model_profile_config,
)
from pbi_agent.schedules import service
from pbi_agent.session_store import SessionStore
from pbi_agent.web.serve import create_app
from pbi_agent.web.session import schedules as schedules_module

from .helpers import _settings

TASK = {"name": "Morning check", "prompt": "Check the deps", "cron": "0 9 * * *"}


class Agent:
    """Stands in for the agent. Runs wait while ``hold`` is set."""

    def __init__(self) -> None:
        self.prompts: list[str] = []
        self.calls: list[dict[str, Any]] = []
        self.models: list[str] = []
        self.hold = False
        self.released = threading.Event()
        self.at_once = 0
        self.most_at_once = 0
        self.error: Exception | None = None
        self._lock = threading.Lock()

    def __call__(self, prompt, runtime, display, **kwargs):
        with self._lock:
            self.prompts.append(prompt)
            self.calls.append(kwargs)
            self.models.append(runtime.settings.model)
            self.at_once += 1
            self.most_at_once = max(self.most_at_once, self.at_once)
        try:
            session_id = kwargs["resume_session_id"]
            with SessionStore() as store:
                store.add_message(session_id, "user", prompt)
            while self.hold and not self.released.wait(0.005):
                if display.interrupt_requested():
                    raise SessionTurnInterrupted
            if self.error is not None:
                raise self.error
            with SessionStore() as store:
                store.add_message(session_id, "assistant", "**All** good.")
            return SimpleNamespace(
                tool_errors=False, text="**All** good.", session_id=session_id
            )
        finally:
            with self._lock:
                self.at_once -= 1


@pytest.fixture
def agent(monkeypatch: pytest.MonkeyPatch) -> Iterator[Agent]:
    fake = Agent()
    monkeypatch.setattr(schedules_module, "run_single_turn_in_directory", fake)
    yield fake
    fake.released.set()


@pytest.fixture
def client(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, agent: Agent
) -> Iterator[TestClient]:
    folder = tmp_path / "project"
    folder.mkdir()
    monkeypatch.chdir(folder)
    app = create_app(_settings())
    with TestClient(app, base_url="http://localhost") as test_client:
        yield test_client
        agent.released.set()


def create(client: TestClient, **values: Any) -> dict[str, Any]:
    response = client.post("/api/schedules", json={**TASK, **values})
    assert response.status_code == 200, response.text
    return response.json()["schedule"]


def get(client: TestClient, schedule_id: str) -> dict[str, Any]:
    schedules = client.get("/api/schedules").json()["schedules"]
    return next(item for item in schedules if item["schedule_id"] == schedule_id)


def history(client: TestClient, schedule_id: str, **params: Any) -> list[dict]:
    response = client.get(f"/api/schedules/{schedule_id}/runs", params=params)
    assert response.status_code == 200
    return response.json()["runs"]


def wait_for(check: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 5
    while not check():
        assert time.monotonic() < deadline, "waited too long"
        time.sleep(0.005)


def wait_for_end(client: TestClient, schedule_id: str, runs: int = 1) -> list[dict]:
    def ended() -> bool:
        found = history(client, schedule_id)
        return len(found) == runs and all(run["finished_at"] for run in found)

    wait_for(ended)
    wait_for(lambda: not client.app.state.manager._schedule_queue.working)  # type: ignore[attr-defined]
    return history(client, schedule_id)


def check_at(client: TestClient, moment: datetime) -> None:
    client.app.state.manager._check_schedules(moment)  # type: ignore[attr-defined]


def due(task: dict[str, Any]) -> datetime:
    return datetime.fromisoformat(task["next_run_at"])


def add_profile(profile_id: str, model: str) -> None:
    create_provider_config(
        ProviderConfig(id="openai", name="OpenAI", kind="openai", api_key="key")
    )
    create_model_profile_config(
        ModelProfileConfig(
            id=profile_id, name=profile_id, provider_id="openai", model=model
        )
    )


# Create, change, delete


def test_a_new_task_is_planned_but_does_not_run(
    client: TestClient, agent: Agent
) -> None:
    task = create(client)
    assert task["enabled"] is True
    assert task["catch_up"] is True
    assert task["max_minutes"] == 60
    assert task["last_run"] is None
    assert due(task).astimezone().strftime("%H:%M") == "09:00"
    check_at(client, due(task) - timedelta(minutes=5))
    assert agent.prompts == []
    assert "UTC" in client.get("/api/schedules").json()["time_zone"]


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"name": "  "}, "Give the task a name."),
        ({"prompt": " "}, "Write the prompt"),
        ({"cron": "* * * * *"}, "The shortest interval is 5 minutes"),
        ({"cron": "nonsense"}, "five fields"),
        ({"cron": "0 0 31 2 *"}, "never comes"),
        ({"profile_id": "missing"}, "'missing' does not exist"),
        ({"max_minutes": 0}, "from 1 to 1440"),
    ],
)
def test_mistakes_are_explained_and_save_nothing(
    client: TestClient, values: dict[str, Any], message: str
) -> None:
    response = client.post("/api/schedules", json={**TASK, **values})
    assert response.status_code == 400
    assert message in response.json()["detail"]
    assert client.get("/api/schedules").json()["schedules"] == []


def test_changes_keep_the_plan_unless_the_time_changes(client: TestClient) -> None:
    task = create(client)
    url = f"/api/schedules/{task['schedule_id']}"
    renamed = client.patch(url, json={"name": "Evening"}).json()["schedule"]
    assert renamed["name"] == "Evening"
    assert renamed["prompt"] == TASK["prompt"]
    assert renamed["next_run_at"] == task["next_run_at"]
    moved = client.patch(url, json={"cron": "0 18 * * *"}).json()["schedule"]
    assert due(moved).astimezone().hour == 18
    off = client.patch(url, json={"enabled": False}).json()["schedule"]
    assert (off["enabled"], off["next_run_at"]) == (False, None)
    on = client.patch(url, json={"enabled": True}).json()["schedule"]
    assert on["next_run_at"] == moved["next_run_at"]


def test_profile_can_be_chosen_and_taken_back(client: TestClient) -> None:
    add_profile("fast", "gpt-5.4-mini")
    task = create(client, profile_id="fast")
    assert task["profile_id"] == "fast"
    url = f"/api/schedules/{task['schedule_id']}"
    assert client.patch(url, json={"name": "x"}).json()["schedule"]["profile_id"]
    cleared = client.patch(url, json={"profile_id": None}).json()["schedule"]
    assert cleared["profile_id"] is None


def test_delete_removes_the_history_and_keeps_the_chats(
    client: TestClient,
) -> None:
    task_id = create(client)["schedule_id"]
    client.post(f"/api/schedules/{task_id}/run")
    session_id = wait_for_end(client, task_id)[0]["session_id"]
    assert client.delete(f"/api/schedules/{task_id}").status_code == 204
    assert client.get("/api/schedules").json()["schedules"] == []
    assert client.get(f"/api/schedules/{task_id}/runs").status_code == 404
    assert client.get(f"/api/sessions/{session_id}").status_code == 200


def test_preview_shows_times_or_the_mistake(client: TestClient) -> None:
    good = client.post("/api/schedules/preview", json={"cron": "0 9 * * *"}).json()
    assert len(good["next_runs"]) == 3
    assert good["error"] is None
    bad = client.post("/api/schedules/preview", json={"cron": "0 99 * * *"}).json()
    assert bad["next_runs"] == []
    assert "hour must be" in bad["error"]


def test_global_management_keeps_runs_in_the_selected_workspace(
    client: TestClient, tmp_path: Path, agent: Agent
) -> None:
    original = Path.cwd()
    other = tmp_path / "Other"
    other.mkdir()
    manager = client.app.state.manager  # type: ignore[attr-defined]
    manager.switch_to_folder(other)
    task = create(client)
    assert task["workspace_path"] == str(other)
    key = str(original).lower()
    task_id = create(client, workspace_key=key)["schedule_id"]
    listed = client.get("/api/schedules").json()
    assert listed["current_workspace"] == str(other).lower()
    assert listed["workspaces"][key] == str(original)
    assert len(listed["schedules"]) == 2
    url = f"/api/schedules/{task_id}"
    assert (
        client.patch(url, json={"name": "x"}).json()["schedule"]["workspace_key"] == key
    )
    agent.hold = True
    assert client.post(f"{url}/run").status_code == 200
    wait_for(lambda: bool(agent.calls))
    assert agent.calls[0]["workspace_root"] == original
    assert client.post(f"{url}/stop").status_code == 200
    assert wait_for_end(client, task_id)[0]["status"] == "interrupted"
    assert client.delete(url).status_code == 204
    assert manager.workspace_root == other
    assert (
        client.post(
            "/api/schedules", json={**TASK, "workspace_key": "unknown"}
        ).status_code
        == 400
    )


def test_due_task_discovers_unopened_workspace(
    client: TestClient, tmp_path: Path, agent: Agent
) -> None:
    folder = tmp_path / "Mixed Case"
    folder.mkdir()
    with SessionStore() as store:
        store.record_recent_workspace(
            directory_key=str(folder),
            root_path=str(folder),
            display_path=str(folder),
            is_sandbox=False,
        )
    task = create(client, workspace_key=str(folder).lower())
    with SessionStore() as store:
        store.update_schedule(
            task["schedule_id"],
            lambda record: replace(
                record,
                next_run_at=service.utc_text(datetime.now(UTC) - timedelta(minutes=1)),
            ),
        )
    manager = client.app.state.manager  # type: ignore[attr-defined]
    stream = manager.get_event_stream("app")
    before = len(stream.snapshot())
    manager._discover_due_workspaces(datetime.now(UTC))
    assert wait_for_end(client, task["schedule_id"])[0]["status"] == "completed"
    wait_for(
        lambda: (
            sum(
                event["type"] == "schedules_updated"
                for event in stream.snapshot()[before:]
            )
            >= 3
        )
    )
    assert agent.calls[0]["workspace_root"] == folder
    assert manager.workspace_root == Path.cwd()


def test_other_sites_cannot_plan_prompts(client: TestClient) -> None:
    headers = {"origin": "https://evil.example"}
    response = client.post("/api/schedules", json=TASK, headers=headers)
    assert response.status_code == 403
    assert client.get("/api/schedules").json()["schedules"] == []


# Runs


def test_a_due_task_runs_in_a_chat_of_its_own(client: TestClient, agent: Agent) -> None:
    add_profile("fast", "gpt-5.4-mini")
    task = create(client, profile_id="fast", allow_browser_use=True)
    assert task["allow_browser_use"] is True
    check_at(client, due(task))
    (run,) = wait_for_end(client, task["schedule_id"])

    assert agent.prompts == ["Check the deps"]
    assert agent.models == ["gpt-5.4-mini"]
    # Nobody watches: no tools that need someone at the computer.
    assert not agent.calls[0].get("attended")
    assert agent.calls[0]["allow_browser_use"] is True
    assert (run["status"], run["reason"]) == ("completed", "schedule")
    assert run["summary"] == "All good."
    assert (run["profile_id"], run["model"]) == ("fast", "gpt-5.4-mini")
    assert run["due_at"] == task["next_run_at"]

    detail = client.get(f"/api/sessions/{run['session_id']}").json()
    assert detail["session"]["schedule_id"] == task["schedule_id"]
    assert detail["session"]["title"].startswith("Morning check · ")
    assert [item["content"] for item in detail["history_items"]] == [
        "Check the deps",
        "**All** good.",
    ]
    updated = get(client, task["schedule_id"])
    assert updated["last_run"]["run_id"] == run["run_id"]
    assert updated["active_run"] is None
    assert due(updated) - due(task) == timedelta(days=1)


def test_a_time_runs_only_once(client: TestClient, agent: Agent) -> None:
    task = create(client)
    check_at(client, due(task))
    check_at(client, due(task))
    check_at(client, due(task) + timedelta(minutes=5))
    wait_for_end(client, task["schedule_id"])
    assert len(agent.prompts) == 1


def test_two_servers_cannot_take_the_same_time(client: TestClient) -> None:
    task_id = create(client)["schedule_id"]
    with SessionStore() as store:
        record = store.get_schedule(task_id)
        assert record is not None
        later = service.next_run(record.cron, datetime.now(UTC) + timedelta(days=2))
        claims = [
            store.claim_schedule_run(
                record, next_run_at=later, owner=owner, reason="schedule"
            )
            for owner in ("one", "two")
        ]
    assert claims[0] is not None
    assert claims[1] is None


def test_skips_a_time_while_the_run_before_works(
    client: TestClient, agent: Agent
) -> None:
    agent.hold = True
    task = create(client, cron="*/5 * * * *")
    check_at(client, due(task))
    wait_for(lambda: len(agent.prompts) == 1)
    check_at(client, due(task) + timedelta(minutes=5))
    current = get(client, task["schedule_id"])
    assert current["active_run"]["status"] == "running"
    assert current["last_run"]["status"] == "skipped"
    assert "still working" in current["last_run"]["error"]
    agent.released.set()
    runs = wait_for_end(client, task["schedule_id"], runs=2)
    assert [run["status"] for run in runs] == ["skipped", "completed"]
    assert len(agent.prompts) == 1


def test_a_missed_task_runs_once_later(client: TestClient, agent: Agent) -> None:
    task = create(client, cron="0 * * * *")
    late = due(task) + timedelta(hours=7, minutes=12)
    check_at(client, late)
    (run,) = wait_for_end(client, task["schedule_id"])
    assert run["reason"] == "catch_up"
    assert len(agent.prompts) == 1
    assert due(get(client, task["schedule_id"])) > late


def test_a_missed_task_can_be_skipped_instead(client: TestClient, agent: Agent) -> None:
    task = create(client, catch_up=False)
    check_at(client, due(task) + timedelta(hours=1))
    (run,) = history(client, task["schedule_id"])
    assert run["status"] == "skipped"
    assert "not running" in run["error"]
    assert agent.prompts == []


def test_a_check_a_few_minutes_late_is_not_a_missed_run(client: TestClient) -> None:
    task = create(client, cron="3 9 * * *", catch_up=False)
    check_at(client, due(task) + timedelta(minutes=2))
    (run,) = wait_for_end(client, task["schedule_id"])
    assert (run["status"], run["reason"]) == ("completed", "schedule")


def test_switched_off_tasks_run_only_by_hand(client: TestClient, agent: Agent) -> None:
    task_id = create(client, enabled=False)["schedule_id"]
    check_at(client, datetime.now(UTC) + timedelta(days=3))
    assert agent.prompts == []
    response = client.post(f"/api/schedules/{task_id}/run")
    assert response.json()["schedule"]["active_run"]["reason"] == "manual"
    (run,) = wait_for_end(client, task_id)
    assert (run["status"], run["reason"]) == ("completed", "manual")
    assert get(client, task_id)["next_run_at"] is None


def test_at_most_two_run_at_once_and_the_rest_wait(
    client: TestClient, agent: Agent
) -> None:
    agent.hold = True
    ids = [create(client, name=f"Task {n}")["schedule_id"] for n in range(4)]
    for task_id in ids:
        assert client.post(f"/api/schedules/{task_id}/run").status_code == 200
    wait_for(lambda: len(agent.prompts) == 2)
    states = [get(client, task_id)["active_run"]["status"] for task_id in ids]
    assert states == ["running", "running", "queued", "queued"]
    # A waiting run can be stopped as well, and never starts.
    client.post(f"/api/schedules/{ids[3]}/stop")
    agent.released.set()
    for task_id in ids:
        wait_for_end(client, task_id)
    assert agent.most_at_once == 2
    assert len(agent.prompts) == 3
    assert history(client, ids[3])[0]["status"] == "interrupted"
    assert history(client, ids[3])[0]["session_id"] is None


def test_stop_ends_the_run(client: TestClient, agent: Agent) -> None:
    agent.hold = True
    task_id = create(client)["schedule_id"]
    url = f"/api/schedules/{task_id}"
    assert client.post(f"{url}/stop").status_code == 409
    client.post(f"{url}/run")
    wait_for(lambda: len(agent.prompts) == 1)
    assert client.post(f"{url}/run").status_code == 409
    assert client.delete(url).status_code == 409
    assert client.post(f"{url}/stop").status_code == 200
    (run,) = wait_for_end(client, task_id)
    assert (run["status"], run["error"]) == ("interrupted", "Stopped.")


def test_the_time_limit_ends_the_run(
    client: TestClient, agent: Agent, monkeypatch: pytest.MonkeyPatch
) -> None:
    timer = threading.Timer
    monkeypatch.setattr(
        schedules_module.threading,
        "Timer",
        lambda seconds, *args, **kwargs: timer(seconds / 1200, *args, **kwargs),
    )
    agent.hold = True
    task_id = create(client, max_minutes=1)["schedule_id"]
    client.post(f"/api/schedules/{task_id}/run")
    (run,) = wait_for_end(client, task_id)
    assert (run["status"], run["error"]) == (
        "failed",
        "Stopped at the time limit of 1 min.",
    )


def test_a_failure_is_saved_and_the_next_run_still_comes(
    client: TestClient, agent: Agent
) -> None:
    agent.error = RuntimeError("The model is not available.")
    task = create(client)
    check_at(client, due(task))
    (run,) = wait_for_end(client, task["schedule_id"])
    assert run["status"] == "failed"
    assert "not available" in run["error"]
    session = client.get(f"/api/sessions/{run['session_id']}").json()
    assert session["status"] == "failed"
    agent.error = None
    check_at(client, due(get(client, task["schedule_id"])))
    runs = wait_for_end(client, task["schedule_id"], runs=2)
    assert [item["status"] for item in runs] == ["completed", "failed"]
    assert len(history(client, task["schedule_id"], status="failed")) == 1
    assert len(history(client, task["schedule_id"], limit=1, offset=1)) == 1


def test_a_deleted_profile_is_an_error_and_not_another_model(
    client: TestClient, agent: Agent
) -> None:
    add_profile("fast", "gpt-5.4-mini")
    task = create(client, profile_id="fast")
    delete_model_profile_config("fast")
    assert "does not exist" in get(client, task["schedule_id"])["problem"]
    check_at(client, due(task))
    (run,) = wait_for_end(client, task["schedule_id"])
    assert run["status"] == "failed"
    assert "'fast' does not exist" in run["error"]
    assert run["session_id"] is None
    assert agent.prompts == []


# Chats of scheduled tasks


def test_chat_list_shows_a_scheduled_chat_once_it_goes_on(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def listed(**params: str) -> list[str]:
        payload = client.get("/api/sessions", params=params).json()
        return [item["session_id"] for item in payload["sessions"]]

    task_id = create(client)["schedule_id"]
    client.post(f"/api/schedules/{task_id}/run")
    session_id = wait_for_end(client, task_id)[0]["session_id"]
    assert listed() == []
    assert listed(scope="global") == []
    assert client.get("/api/bootstrap").json()["sessions"] == []
    assert listed(q="Check the deps") == [session_id]
    assert listed(scheduled="true") == [session_id]
    client.patch(f"/api/sessions/{session_id}", json={"pinned": True})
    assert listed(pins_first="true") == [session_id]
    assert listed() == []
    client.patch(f"/api/sessions/{session_id}", json={"pinned": False})
    assert listed(pins_first="true") == []
    assert listed(scope="global", scheduled="true") == [session_id]

    monkeypatch.setattr(
        "pbi_agent.web.session.workers.run_session_loop",
        lambda _runtime, display, **_kwargs: display.user_prompt() and 0,
    )
    response = client.post(
        f"/api/sessions/{session_id}/messages", json={"text": "Tell me more"}
    )
    assert response.status_code == 200, response.text
    assert listed() == [session_id]


def test_nobody_writes_into_a_run_at_work(client: TestClient, agent: Agent) -> None:
    agent.hold = True
    task_id = create(client)["schedule_id"]
    client.post(f"/api/schedules/{task_id}/run")
    wait_for(lambda: len(agent.prompts) == 1)
    run = get(client, task_id)["active_run"]
    live = client.get(f"/api/sessions/{run['session_id']}").json()["live_session"]
    assert (live["kind"], live["task_id"]) == ("schedule", task_id)
    response = client.post(
        f"/api/sessions/{run['session_id']}/messages", json={"text": "Hello"}
    )
    assert response.status_code == 400
    assert "still working" in response.json()["detail"]
    assert client.delete(f"/api/sessions/{run['session_id']}").status_code != 204
    # The stop button of the chat works too.
    client.post(f"/api/sessions/{run['session_id']}/interrupt")
    assert wait_for_end(client, task_id)[0]["status"] == "interrupted"


def test_a_deleted_chat_leaves_the_history(client: TestClient) -> None:
    task_id = create(client)["schedule_id"]
    client.post(f"/api/schedules/{task_id}/run")
    session_id = wait_for_end(client, task_id)[0]["session_id"]
    assert client.delete(f"/api/sessions/{session_id}").status_code == 204
    (run,) = history(client, task_id)
    assert (run["status"], run["session_id"]) == ("completed", None)


def test_pages_hear_about_every_step(client: TestClient) -> None:
    task_id = create(client)["schedule_id"]
    stream = client.app.state.manager.get_event_stream("app")  # type: ignore[attr-defined]
    before = len(stream.snapshot())
    client.post(f"/api/schedules/{task_id}/run")
    wait_for_end(client, task_id)
    events = stream.snapshot()[before:]
    updates = [item for item in events if item["type"] == "schedules_updated"]
    assert len(updates) >= 3
    assert {item["payload"]["schedule_id"] for item in updates} == {task_id}
    ended = [item for item in events if item["type"] == "live_session_ended"]
    assert ended[0]["payload"]["live_session"]["kind"] == "schedule"


# Closing the app


def test_closing_the_app_stops_runs_and_starts_no_others(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, agent: Agent
) -> None:
    monkeypatch.chdir(tmp_path)
    agent.hold = True
    with TestClient(create_app(_settings()), base_url="http://localhost") as first:
        ids = [create(first, name=f"Task {n}")["schedule_id"] for n in range(3)]
        for task_id in ids:
            first.post(f"/api/schedules/{task_id}/run")
        wait_for(lambda: len(agent.prompts) == 2)
    with SessionStore() as store:
        runs = [store.list_schedule_runs(task_id)[0] for task_id in ids]
    assert {run.status for run in runs} == {"interrupted"}
    assert all("closed" in (run.error or "") for run in runs)
    assert len(agent.prompts) == 2


def test_the_next_start_ends_lost_runs_and_catches_up(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, agent: Agent
) -> None:
    monkeypatch.chdir(tmp_path)
    with TestClient(create_app(_settings()), base_url="http://localhost") as first:
        lost = create(first, name="Lost", enabled=False)["schedule_id"]
        missed = create(first, name="Missed")["schedule_id"]
    with SessionStore() as store:
        record = store.get_schedule(lost)
        assert record is not None
        # The process died in the middle of this run.
        assert store.add_schedule_run(record, owner="gone") is not None
        due_at = service.utc_text(datetime.now(UTC) - timedelta(hours=3))
        store.update_schedule(
            missed, lambda current: replace(current, next_run_at=due_at)
        )
    with TestClient(create_app(_settings()), base_url="http://localhost") as second:
        assert history(second, lost)[0]["status"] == "interrupted"
        # The check at the start finds it, without waiting for five minutes.
        (run,) = wait_for_end(second, missed)
        assert (run["status"], run["reason"]) == ("completed", "catch_up")


def unopened_task(client: TestClient, folder: Path) -> str:
    folder.mkdir()
    with SessionStore() as store:
        store.record_recent_workspace(
            directory_key=str(folder),
            root_path=str(folder),
            display_path=str(folder),
            is_sandbox=False,
        )
    return create(client, workspace_key=str(folder).lower())["schedule_id"]


def test_background_owner_releases_lease_for_second_server(
    client: TestClient, tmp_path: Path, agent: Agent, monkeypatch
) -> None:
    folder = tmp_path / "Second"
    task_id = unopened_task(client, folder)
    ids = [
        task_id,
        *(
            create(client, name=f"Other {n}", workspace_key=str(folder).lower())[
                "schedule_id"
            ]
            for n in range(2)
        ),
    ]
    agent.hold = True
    for item in ids:
        assert client.post(f"/api/schedules/{item}/run").status_code == 200
    wait_for(lambda: len(agent.calls) == 2)
    assert get(client, ids[-1])["active_run"]["status"] == "queued"
    with SessionStore() as store:
        assert store.has_active_web_manager_lease(str(folder), stale_after_seconds=30)
        agent.released.set()
        for item in ids:
            assert wait_for_end(client, item)[0]["status"] == "completed"
        wait_for(
            lambda: (
                not store.has_active_web_manager_lease(
                    str(folder), stale_after_seconds=30
                )
            )
        )
    monkeypatch.chdir(folder)
    with TestClient(create_app(_settings()), base_url="http://localhost") as second:
        assert get(second, task_id)["last_run"]["status"] == "completed"


def test_opening_background_workspace_keeps_its_lease(
    client: TestClient, tmp_path: Path, agent: Agent
) -> None:
    folder = tmp_path / "Opened"
    task_id = unopened_task(client, folder)
    agent.hold = True
    assert client.post(f"/api/schedules/{task_id}/run").status_code == 200
    wait_for(lambda: bool(agent.calls))
    manager = client.app.state.manager  # type: ignore[attr-defined]
    manager.switch_to_folder(folder)
    agent.released.set()
    wait_for_end(client, task_id)
    assert manager.workspace_root == folder
    with SessionStore() as store:
        assert store.has_active_web_manager_lease(str(folder), stale_after_seconds=30)


def test_stop_abandoned_run_without_folder_but_not_live_owner(
    client: TestClient, tmp_path: Path
) -> None:
    folder = tmp_path / "Missing"
    task_id = unopened_task(client, folder)
    folder.rmdir()
    url = f"/api/schedules/{task_id}"
    with SessionStore() as store:
        task = store.get_schedule(task_id)
        assert task is not None
        assert store.acquire_web_manager_lease(
            task.directory, owner_id="other", stale_after_seconds=30
        )
        assert store.add_schedule_run(task, owner="other")
        assert client.post(f"{url}/stop").status_code == 409
        assert store.release_web_manager_lease(task.directory, owner_id="other")
    assert client.post(f"{url}/stop").status_code == 200
    assert history(client, task_id)[0]["status"] == "interrupted"
    assert client.delete(url).status_code == 204


def test_late_discovery_cannot_start_owner_after_shutdown(
    client: TestClient, tmp_path: Path, monkeypatch
) -> None:
    folder = tmp_path / "Late"
    unopened_task(client, folder)
    manager = client.app.state.manager  # type: ignore[attr-defined]

    def late_result(*_args):
        manager.shutdown()
        return [str(folder).lower()]

    monkeypatch.setattr(SessionStore, "due_schedule_directories", late_result)
    monkeypatch.setattr(
        manager,
        "_schedule_owner_locked",
        lambda *_: pytest.fail("started after shutdown"),
    )
    manager._discover_due_workspaces(datetime.now(UTC))
