"""A chat with everything real but the answers of the model."""

from __future__ import annotations

import json
import threading
import time
import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from pbi_agent.config import (
    ModelProfileConfig,
    ProviderConfig,
    Settings,
    create_model_profile_config,
    create_provider_config,
    delete_model_profile_config,
    load_internal_config,
)
from pbi_agent.session_store import SessionStore
from pbi_agent.tools.background_tasks import BACKGROUND_RESULT_TAG
from pbi_agent.web.serve import create_app
from pbi_agent.web.session.next_prompts import (
    _QUESTION,
    _SYSTEM_PROMPT,
    clean_suggestion,
)
from pbi_agent.web.session.state import NextPromptJob


class _Model:
    """Answers turns at once, and suggestions when the test allows it."""

    def __init__(self, respond: Callable[[dict[str, Any]], Any]) -> None:
        self._respond = respond
        self.turns: list[dict[str, Any]] = []
        self.titles: list[dict[str, Any]] = []
        self.suggestions: list[dict[str, Any]] = []
        self.suggestion = "Run the tests."
        self.fail_turns = False
        self.refuse_suggestions = False
        self.release = threading.Event()
        self.release.set()

    def urlopen(self, request: urllib.request.Request, timeout: float | None = None):
        del timeout
        assert isinstance(request.data, bytes)
        body = json.loads(request.data)
        if "short chat title" in body["messages"][0]["content"]:
            self.titles.append(body)
            answer = '"Login fix."'
        elif body["messages"][-1]["content"] == _QUESTION:
            answer = self.suggestion
            self.suggestions.append(body)
            assert self.release.wait(10)
            if self.refuse_suggestions:
                raise RuntimeError("context_length_exceeded")
        else:
            self.turns.append(body)
            if self.fail_turns:
                raise ValueError("broken")
            answer = f"Answer {len(self.turns)}"
        return self._respond(
            {
                "id": "x",
                "model": "test-model",
                "choices": [{"message": {"role": "assistant", "content": answer}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 10},
            }
        )


@pytest.fixture
def model(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, make_http_response
) -> _Model:
    fake = _Model(make_http_response)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(urllib.request, "urlopen", fake.urlopen)
    return fake


@pytest.fixture
def client(model: _Model) -> Iterator[TestClient]:
    settings = Settings(
        api_key="key",
        provider="generic",
        model="test-model",
        max_retries=0,
        generic_api_url="http://127.0.0.1:9/v1/chat/completions",
    )
    with TestClient(create_app(settings), base_url="http://localhost") as current:
        yield current
        model.release.set()


def _until(check: Callable[[], Any]) -> Any:
    deadline = time.monotonic() + 10
    while not (value := check()):
        assert time.monotonic() < deadline
        time.sleep(0.01)
    return value


def _start(client: TestClient) -> str:
    return client.post("/api/sessions", json={}).json()["session"]["session_id"]


def _send(client: TestClient, session_id: str, text: str) -> None:
    response = client.post(f"/api/sessions/{session_id}/messages", json={"text": text})
    assert response.status_code == 200, response.text


def _live(client: TestClient) -> Any:
    (live,) = client.app.state.manager._live_sessions.values()  # type: ignore[attr-defined]
    return live


def _idle(client: TestClient, model: _Model, turns: int) -> Any:
    _until(lambda: len(model.turns) == turns)
    live = _live(client)
    _until(lambda: not live.turn_in_progress and live.snapshot.input_enabled)
    return live


def _finish_suggestions(model: _Model, count: int) -> None:
    _until(lambda: len(model.suggestions) == count)
    model.release.set()
    _until(
        lambda: (
            not any(
                thread.name.startswith("pbi-agent-next-prompt")
                for thread in threading.enumerate()
            )
        )
    )


def _configure(client: TestClient, *, enabled: bool, profile_id: str | None) -> Any:
    config = client.get("/api/config/bootstrap").json()
    return client.put(
        "/api/config/next-prompt",
        json={"suggest_next_prompt": enabled, "next_prompt_profile_id": profile_id},
        headers={"If-Match": config["config_revision"]},
    )


def test_a_finished_turn_suggests_the_next_message(
    client: TestClient, model: _Model
) -> None:
    session_id = _start(client)
    _send(client, session_id, "Add a test")
    live = _idle(client, model, 1)
    _until(lambda: live.snapshot.next_prompt == "Run the tests.")

    (suggestion,) = model.suggestions
    assert "tools" not in suggestion
    assert suggestion["model"] == "test-model"
    assert suggestion["messages"] == [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content": "Add a test"},
        {"role": "assistant", "content": "Answer 1"},
        {"role": "user", "content": _QUESTION},
    ]

    # It only shows up: nothing is sent or saved until the user clicks.
    assert len(model.turns) == 1
    with SessionStore() as store:
        texts = [item.content for item in store.list_messages(session_id)]
        saved = store.get_session(session_id)
        runs = {run.agent_type: run for run in store.list_run_sessions(session_id)}
        assert store.get_latest_session_run(session_id) == runs["session_turn"]
    assert texts == ["Add a test", "Answer 1"]
    # Its cost has a run of its own, apart from the total of the session.
    assert saved is not None and saved.input_tokens == 100
    assert live.snapshot.session_usage["input_tokens"] == 100
    assert runs["next_prompt"].input_tokens == 100
    assert runs["next_prompt"].agent_name == "next_prompt"

    # The next turn takes it away. Then every message of the chat counts.
    model.release.clear()
    _send(client, session_id, "Run the tests.")
    _idle(client, model, 2)
    assert live.snapshot.next_prompt is None
    assert _QUESTION not in json.dumps(model.turns[1])
    _finish_suggestions(model, 2)
    assert [item["content"] for item in model.suggestions[1]["messages"][1:]] == [
        "Add a test",
        "Answer 1",
        "Run the tests.",
        "Answer 2",
        _QUESTION,
    ]


def test_only_what_was_written_is_sent(client: TestClient, model: _Model) -> None:
    session_id = _start(client)
    model.suggestion = "NONE"
    _send(client, session_id, "One")
    _idle(client, model, 1)
    _finish_suggestions(model, 1)
    with SessionStore() as store:
        first = store.list_messages(session_id)[0]
        store.set_message_prompt_context(first.id, "SKILL CATALOG")
        store._conn.execute(
            "UPDATE messages SET image_attachments_json = ? WHERE id = ?",
            (
                json.dumps(
                    [
                        {
                            "upload_id": "gone",
                            "name": "a.png",
                            "mime_type": "image/png",
                            "byte_count": 1,
                            "preview_url": "/a.png",
                        }
                    ]
                ),
                first.id,
            ),
        )
        store._conn.commit()
    ran = client.post(
        f"/api/sessions/{session_id}/shell-command", json={"command": "echo LOCAL"}
    )
    assert ran.status_code == 200, ran.text
    with SessionStore() as store:
        assert any("LOCAL" in m.content for m in store.list_messages(session_id))
    service = client.app.state.manager  # type: ignore[attr-defined]
    live = _live(client)
    job = live.next_prompt_job = NextPromptJob()
    service._suggest_next_prompt(live, job)
    sent = model.suggestions[-1]["messages"]
    assert [item["content"] for item in sent[1:]] == ["One", "Answer 1", _QUESTION]


def test_background_results_are_not_sent(client: TestClient, model: _Model) -> None:
    session_id = _start(client)
    model.suggestion = "NONE"
    _send(client, session_id, "One")
    live = _idle(client, model, 1)
    _finish_suggestions(model, 1)
    result = (
        f'<{BACKGROUND_RESULT_TAG} task_id="1">RAW OUTPUT</{BACKGROUND_RESULT_TAG}>'
    )
    client.app.state.manager.submit_session_input(  # type: ignore[attr-defined]
        live.live_session_id, text=result
    )
    _idle(client, model, 2)
    _finish_suggestions(model, 2)
    # The chat got it, and only the answer to it goes on.
    assert "RAW OUTPUT" in json.dumps(model.turns[1])
    sent = model.suggestions[1]["messages"]
    assert [item["content"] for item in sent[1:]] == [
        "One",
        "Answer 1",
        "Answer 2",
        _QUESTION,
    ]


def test_a_chosen_model_writes_the_suggestion(
    client: TestClient, model: _Model
) -> None:
    _create_small_profile()
    unknown = _configure(client, enabled=True, profile_id="nope")
    assert unknown.status_code == 404
    saved = _configure(client, enabled=True, profile_id="small").json()
    assert saved["next_prompt_profile_id"] == "small"
    assert load_internal_config().web.next_prompt_profile_id == "small"

    _send(client, _start(client), "One")
    live = _idle(client, model, 1)
    _until(lambda: live.snapshot.next_prompt)
    assert model.turns[0]["model"] == "test-model"
    assert model.suggestions[0]["model"] == "small-model"

    delete_model_profile_config("small")
    assert load_internal_config().web.next_prompt_profile_id is None


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("Run the tests.", "Run the tests."),
        ('  "Run the tests."\n', "Run the tests."),
        ("« Lance les tests. »", "Lance les tests."),
        ('Rename "a" to "b"', 'Rename "a" to "b"'),
        ("/commit", "/commit"),
        ("/commit and push", "/commit and push"),
        ("/commits", None),
        ("/new", None),
        ("/", None),
        ("NONE", None),
        ("None.", None),
        ("", None),
        ("One.\nTwo.", None),
        ("x" * 301, None),
        ("!rm -rf .", None),
        ("`!ls`", None),
    ],
)
def test_only_plain_prompts_and_own_commands_are_suggested(
    answer: str, expected: str | None
) -> None:
    assert clean_suggestion(answer, {"/commit"}) == expected


def test_a_project_command_can_be_suggested(
    client: TestClient, model: _Model, tmp_path: Path
) -> None:
    folder = tmp_path / ".agents" / "commands"
    folder.mkdir(parents=True)
    (folder / "ship.md").write_text(
        "---\nname: ship\ndescription: Ship\n---\nShip it.", encoding="utf-8"
    )
    model.suggestion = "/ship"
    _send(client, _start(client), "One")
    live = _idle(client, model, 1)
    _until(lambda: live.snapshot.next_prompt == "/ship")


def test_a_refused_request_stays_silent(client: TestClient, model: _Model) -> None:
    session_id = _start(client)
    model.refuse_suggestions = True
    _send(client, session_id, "One")
    live = _idle(client, model, 1)
    _finish_suggestions(model, 1)
    assert live.snapshot.next_prompt is None
    assert live.snapshot.fatal_error is None
    assert [item["role"] for item in live.snapshot.items] == ["user", "assistant"]
    _send(client, session_id, "Two")
    _idle(client, model, 2)


def test_a_late_suggestion_is_dropped(client: TestClient, model: _Model) -> None:
    session_id = _start(client)
    model.release.clear()
    model.suggestion = "Old"
    _send(client, session_id, "One")
    live = _idle(client, model, 1)
    _until(lambda: len(model.suggestions) == 1)
    old_job = live.next_prompt_job

    model.suggestion = "New"
    _send(client, session_id, "Two")
    _idle(client, model, 2)
    _until(lambda: len(model.suggestions) == 2)
    assert old_job.cancelled.is_set() and live.next_prompt_job is not old_job
    model.release.set()
    _until(lambda: live.snapshot.next_prompt)
    _until(
        lambda: (
            not any(
                thread.name.startswith("pbi-agent-next-prompt")
                for thread in threading.enumerate()
            )
        )
    )
    assert live.snapshot.next_prompt == "New"


def test_a_deleted_session_leaves_nothing_behind(
    client: TestClient, model: _Model
) -> None:
    session_id = _start(client)
    model.release.clear()
    _send(client, session_id, "Secret plan")
    _idle(client, model, 1)
    _until(lambda: len(model.suggestions) == 1)
    assert client.delete(f"/api/sessions/{session_id}").status_code == 204
    _finish_suggestions(model, 1)
    with SessionStore() as store:
        for table in ("run_sessions", "observability_events"):
            rows = store._conn.execute(
                f"SELECT * FROM {table} WHERE session_id = ?", (session_id,)
            ).fetchall()
            assert rows == []


def test_a_failed_turn_suggests_nothing(client: TestClient, model: _Model) -> None:
    session_id = _start(client)
    model.suggestion = "NONE"
    _send(client, session_id, "One")
    live = _idle(client, model, 1)
    _until(lambda: len(model.suggestions) == 1)
    model.fail_turns = True
    _send(client, session_id, "Two")
    _until(lambda: live.ended_at)
    assert live.next_prompt_job is None
    assert live.snapshot.next_prompt is None
    assert len(model.suggestions) == 1


def test_turning_suggestions_off(client: TestClient, model: _Model) -> None:
    config = client.get("/api/config/bootstrap").json()
    assert config["suggest_next_prompt"] is True
    assert config["next_prompt_profile_id"] is None
    saved = _configure(client, enabled=False, profile_id=None)
    assert saved.json()["suggest_next_prompt"] is False
    assert load_internal_config().web.suggest_next_prompt is False

    _send(client, _start(client), "One")
    live = _idle(client, model, 1)
    _until(lambda: live.next_prompt_job.started)
    _finish_suggestions(model, 0)
    assert live.snapshot.next_prompt is None


def _create_small_profile() -> None:
    create_provider_config(
        ProviderConfig(
            id="small",
            name="Small",
            kind="generic",
            api_key="key",
            generic_api_url="http://127.0.0.1:9/v1/chat/completions",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="small", name="Small", provider_id="small", model="small-model"
        )
    )


@pytest.mark.parametrize("profile_id", [None, "small"])
def test_title_uses_selected_model(
    client: TestClient, model: _Model, profile_id: str | None
) -> None:
    _create_small_profile()
    config = client.get("/api/config/bootstrap").json()
    assert config["generate_titles"] is False
    assert config["title_mode"] == "local"
    headers = {"If-Match": config["config_revision"]}
    url = "/api/config/titles"
    assert (
        client.put(
            url,
            json={
                "generate_titles": True,
                "title_mode": "model",
                "title_profile_id": "missing",
            },
            headers=headers,
        ).status_code
        == 404
    )
    saved = client.put(
        url,
        json={
            "generate_titles": True,
            "title_mode": "model",
            "title_profile_id": profile_id,
        },
        headers=headers,
    )
    assert saved.status_code == 200
    assert load_internal_config().web.title_profile_id == profile_id
    session_id = _start(client)
    _send(client, session_id, "Please fix login")
    _idle(client, model, 1)

    def titled() -> bool:
        with SessionStore() as store:
            record = store.get_session(session_id)
            return record is not None and record.title == "Login fix"

    _until(titled)
    disabled = client.put(
        url,
        json={
            "generate_titles": False,
            "title_mode": "model",
            "title_profile_id": profile_id,
        },
        headers={"If-Match": saved.json()["config_revision"]},
    )
    assert disabled.status_code == 200
    assert not load_internal_config().web.generate_titles
    assert load_internal_config().web.title_profile_id == profile_id
    assert model.titles[0]["model"] == ("small-model" if profile_id else "test-model")
    assert model.titles[0]["messages"][-1]["content"] == "Please fix login"
    if profile_id:
        delete_model_profile_config(profile_id)
        assert not load_internal_config().web.generate_titles
