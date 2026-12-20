from __future__ import annotations

import asyncio
import json
import logging
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from pbi_agent.session_store import SESSION_DB_PATH_ENV, SessionStore
from pbi_agent.web.api.routes.events import _iter_sse_events, _resolve_since
from pbi_agent.web.serve import create_app
from pbi_agent.web.session.state import _MAX_SUBSCRIBER_QUEUE_SIZE, EventStream

from .helpers import _decode_sse_payload, _settings


def test_task_creation_is_visible_on_app_event_stream() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        create_response = client.post(
            "/api/tasks",
            json={"title": "Task A", "prompt": "Investigate the workspace layout"},
        )
        assert create_response.status_code == 200
        event = app.state.manager.get_event_stream("app").snapshot()[-1]

    assert event["type"] == "task_updated"
    assert event["payload"]["task"]["title"] == "Task A"


def test_event_stream_since_skips_snapshot_events_at_or_before_cursor() -> None:
    app = create_app(_settings())
    manager = app.state.manager
    stream = manager.get_event_stream("app")
    first = stream.publish("first", {})
    second = stream.publish("second", {})

    async def collect() -> dict[str, object]:
        iterator = _iter_sse_events(stream, since=int(first["seq"]))
        try:
            await anext(iterator)
            return _decode_sse_payload(await anext(iterator))
        finally:
            await iterator.aclose()

    event = asyncio.run(collect())

    assert event["seq"] == second["seq"]
    assert event["type"] == "second"


def test_sse_event_stream_sends_connected_and_filters_by_cursor() -> None:
    app = create_app(_settings())
    manager = app.state.manager
    stream = manager.get_event_stream("app")
    first = stream.publish("first", {})
    second = stream.publish("second", {})

    async def collect() -> list[str]:
        iterator = _iter_sse_events(stream, since=int(first["seq"]))
        try:
            return [await anext(iterator), await anext(iterator)]
        finally:
            await iterator.aclose()

    connected_raw, event_raw = asyncio.run(collect())

    assert _decode_sse_payload(connected_raw)["type"] == "server.connected"
    event = _decode_sse_payload(event_raw)
    assert event["seq"] == second["seq"]
    assert event["type"] == "second"
    assert f"id: {second['seq']}" in event_raw


def test_event_stream_subscriber_queue_overflow_enqueues_recovery_control() -> None:
    app = create_app(_settings())
    stream = app.state.manager.get_event_stream("app")

    async def fill_slow_subscriber() -> tuple[
        list[dict[str, object]], list[BaseException]
    ]:
        loop = asyncio.get_running_loop()
        loop_errors: list[BaseException] = []

        def capture_loop_error(_loop, context) -> None:
            exception = context.get("exception")
            if isinstance(exception, BaseException):
                loop_errors.append(exception)

        previous_handler = loop.get_exception_handler()
        loop.set_exception_handler(capture_loop_error)
        subscriber_id, queue = stream.subscribe()
        try:
            assert queue.maxsize == _MAX_SUBSCRIBER_QUEUE_SIZE
            for index in range(_MAX_SUBSCRIBER_QUEUE_SIZE + 5):
                stream.publish("item", {"index": index})
            await asyncio.sleep(0)
            queued = [queue.get_nowait() for _ in range(queue.qsize())]
        finally:
            stream.unsubscribe(subscriber_id)
            loop.set_exception_handler(previous_handler)
        return queued, loop_errors

    queued_events, loop_errors = asyncio.run(fill_slow_subscriber())

    assert loop_errors == []
    assert 0 < len(queued_events) <= _MAX_SUBSCRIBER_QUEUE_SIZE
    assert queued_events[0]["type"] == "server.replay_incomplete"
    assert queued_events[0]["seq"] == _MAX_SUBSCRIBER_QUEUE_SIZE + 1
    assert queued_events[0]["payload"] == {
        "reason": "subscriber_queue_overflow",
        "latest_seq": _MAX_SUBSCRIBER_QUEUE_SIZE + 1,
    }
    assert [int(event["seq"]) for event in queued_events[1:]] == list(
        range(_MAX_SUBSCRIBER_QUEUE_SIZE + 2, _MAX_SUBSCRIBER_QUEUE_SIZE + 6)
    )
    assert [int(event["seq"]) for event in stream.snapshot()] == list(
        range(6, _MAX_SUBSCRIBER_QUEUE_SIZE + 6)
    )


def test_event_stream_publish_ignores_closed_subscriber_loop() -> None:
    app = create_app(_settings())
    stream = app.state.manager.get_event_stream("app")
    loop = asyncio.new_event_loop()

    async def subscribe() -> str:
        subscriber_id, _queue = stream.subscribe()
        return subscriber_id

    subscriber_id = loop.run_until_complete(subscribe())
    loop.close()

    stream.publish("item", {})

    assert stream.subscriber_count() == 0
    stream.unsubscribe(subscriber_id)


def test_event_stream_transient_replay_until_durable_cursor_passes() -> None:
    stream = EventStream()

    async def publish_with_subscriber() -> tuple[
        dict[str, object], dict[str, object], dict[str, object]
    ]:
        subscriber_id, _queue = stream.subscribe()
        try:
            first_event = stream.publish("message_added", {"item_id": "durable-1"})
            transient_event = stream.publish_transient(
                "message_added", {"item_id": "temp-1"}
            )
            second_event = stream.publish("message_added", {"item_id": "durable-2"})
            return first_event, transient_event, second_event
        finally:
            stream.unsubscribe(subscriber_id)

    first, transient, second = asyncio.run(publish_with_subscriber())

    assert first["seq"] == 1
    assert transient["seq"] == 0
    assert transient["payload"]["transient"] is True
    assert second["seq"] == 2
    assert [event["seq"] for event in stream.snapshot()] == [1, 2]
    assert stream.bounds() == (1, 2)

    replay = stream.replay_snapshot(include_transient_since=1)
    assert [event["payload"]["item_id"] for event in replay] == [
        "durable-1",
        "durable-2",
        "temp-1",
    ]
    assert [
        event["payload"]["item_id"]
        for event in stream.replay_snapshot(include_transient_since=1)
    ] == [
        "durable-1",
        "durable-2",
        "temp-1",
    ]
    assert [
        event["payload"]["item_id"]
        for event in stream.replay_snapshot(include_transient_since=2)
    ] == [
        "durable-1",
        "durable-2",
    ]


def test_event_stream_deliver_transient_is_not_replayed_or_counted() -> None:
    stream = EventStream()

    async def deliver_with_subscriber() -> tuple[dict[str, object], dict[str, object]]:
        subscriber_id, queue = stream.subscribe()
        try:
            delivered = stream.deliver_transient(
                "workspace_switched",
                {"workspace_key": "new"},
            )
            await asyncio.sleep(0)
            queued = queue.get_nowait()
            return delivered, queued
        finally:
            stream.unsubscribe(subscriber_id)

    delivered_event, queued_event = asyncio.run(deliver_with_subscriber())

    assert queued_event == delivered_event
    assert delivered_event["seq"] == 0
    assert delivered_event["payload"] == {"workspace_key": "new", "transient": True}
    assert stream.snapshot() == []
    assert stream.bounds() == (None, 0)
    assert stream.replay_snapshot(include_transient_since=0) == []


def test_event_stream_replays_no_subscriber_transient_once_even_at_latest_cursor() -> (
    None
):
    stream = EventStream()
    stream.publish("input_state", {"enabled": False})
    stream.publish_transient("message_added", {"item_id": "temp-input"})
    stream.publish_transient("message_added", {"item_id": "temp-output"})
    stream.publish("input_state", {"enabled": True})

    replay = stream.replay_snapshot(include_transient_since=2)
    assert [event["seq"] for event in replay] == [1, 2, 0, 0]
    assert [event["payload"].get("item_id") for event in replay[-2:]] == [
        "temp-input",
        "temp-output",
    ]

    second_replay = stream.replay_snapshot(include_transient_since=2)
    assert [event["seq"] for event in second_replay] == [1, 2]


def test_sse_replays_pending_transient_events_without_advancing_cursor() -> None:
    stream = EventStream()

    async def publish_with_subscriber() -> None:
        subscriber_id, _queue = stream.subscribe()
        try:
            stream.publish("message_added", {"item_id": "durable-1"})
            stream.publish_transient("message_added", {"item_id": "temp-1"})
            stream.publish("message_added", {"item_id": "durable-2"})
        finally:
            stream.unsubscribe(subscriber_id)

    asyncio.run(publish_with_subscriber())

    async def collect(since: int, event_count: int) -> list[dict[str, object]]:
        iterator = _iter_sse_events(stream, since=since)
        events: list[dict[str, object]] = []
        try:
            while len(events) < event_count:
                chunk = await asyncio.wait_for(anext(iterator), timeout=1)
                raw = "".join(
                    line.removeprefix("data: ")
                    for line in chunk.splitlines()
                    if line.startswith("data: ")
                )
                events.append(json.loads(raw))
        finally:
            await iterator.aclose()
        return events

    events = asyncio.run(collect(0, 4))

    assert [event["seq"] for event in events] == [0, 1, 2, 0]
    assert [event["type"] for event in events] == [
        "server.connected",
        "message_added",
        "message_added",
        "message_added",
    ]
    assert events[-1]["payload"] == {"item_id": "temp-1", "transient": True}

    resumed_events = asyncio.run(collect(1, 3))
    assert [event["seq"] for event in resumed_events] == [1, 2, 0]
    assert resumed_events[-1]["payload"] == {"item_id": "temp-1", "transient": True}

    assert [
        event["payload"]["item_id"]
        for event in stream.replay_snapshot(include_transient_since=2)
    ] == ["durable-1", "durable-2"]


def test_sse_event_stream_disconnects_on_subscriber_queue_overflow(monkeypatch) -> None:
    app = create_app(_settings())
    stream = app.state.manager.get_event_stream("app")

    async def collect() -> tuple[str, dict[str, object], str, dict[str, object]]:
        queue: asyncio.Queue = asyncio.Queue(maxsize=_MAX_SUBSCRIBER_QUEUE_SIZE)
        queue.put_nowait(
            {
                "seq": 8,
                "type": "item",
                "payload": {},
                "created_at": "2026-05-05T00:00:00Z",
            }
        )
        queue.put_nowait(
            {
                "seq": 12,
                "type": "server.replay_incomplete",
                "payload": {
                    "reason": "subscriber_queue_overflow",
                    "latest_seq": 12,
                },
                "created_at": "2026-05-05T00:00:01Z",
            }
        )
        queue.put_nowait(
            {
                "seq": 13,
                "type": "item",
                "payload": {},
                "created_at": "2026-05-05T00:00:02Z",
            }
        )
        monkeypatch.setattr(stream, "subscribe", lambda: ("slow", queue))
        monkeypatch.setattr(stream, "unsubscribe", lambda _subscriber_id: None)
        monkeypatch.setattr(stream, "snapshot", lambda: [])
        monkeypatch.setattr(stream, "bounds", lambda: (8, 12))
        iterator = _iter_sse_events(stream, since=0, requested_since=0)
        try:
            connected = _decode_sse_payload(await anext(iterator))
            assert connected["type"] == "server.connected"
            item_raw = await anext(iterator)
            item = _decode_sse_payload(item_raw)
            control_raw = await anext(iterator)
            control = _decode_sse_payload(control_raw)
            with pytest.raises(StopAsyncIteration):
                await anext(iterator)
            return item_raw, item, control_raw, control
        finally:
            await iterator.aclose()

    item_raw, item, control_raw, event = asyncio.run(collect())

    assert item["type"] == "item"
    assert item["seq"] == 8
    assert "id: 8" in item_raw
    assert event["type"] == "server.replay_incomplete"
    assert event["seq"] == 12
    assert event["payload"] == {
        "reason": "subscriber_queue_overflow",
        "requested_since": 8,
        "resolved_since": 8,
        "oldest_available_seq": 9,
        "latest_seq": 12,
        "snapshot_required": True,
    }
    assert "id: 12" in control_raw
    assert _resolve_since(0, "12") == 12


def test_sse_event_stream_logs_subscription_replay_range_and_unsubscribe(
    caplog,
) -> None:
    caplog.set_level(logging.INFO, logger="pbi_agent.web.api.routes.events")
    app = create_app(_settings())
    stream = app.state.manager.get_event_stream("app")
    stream.publish("snapshot", {"index": 2})
    replay_events = [
        {
            "seq": 2,
            "type": "replay",
            "payload": {"index": 1},
            "created_at": "2026-05-04T00:00:00Z",
        }
    ]

    async def collect() -> list[str]:
        iterator = _iter_sse_events(
            stream,
            since=1,
            requested_since=1,
            replay_events=replay_events,
            log_context={"endpoint": "stream", "stream_kind": "app"},
        )
        try:
            return [await anext(iterator), await anext(iterator)]
        finally:
            await iterator.aclose()

    frames = asyncio.run(collect())
    records = [
        record.pbi_sse for record in caplog.records if hasattr(record, "pbi_sse")
    ]

    assert _decode_sse_payload(frames[1])["seq"] == 2
    assert [record["action"] for record in records] == ["subscribe", "unsubscribe"]
    subscribe = records[0]
    assert subscribe["replay_count"] == 1
    assert subscribe["replay_from_seq"] == 2
    assert subscribe["replay_to_seq"] == 2
    assert subscribe["snapshot_count"] == 1
    assert subscribe["latest_seq"] == 1
    assert subscribe["requested_since"] == 1
    assert subscribe["resolved_since"] == 1
    assert isinstance(subscribe["subscriber_id"], str)
    unsubscribe = records[1]
    assert unsubscribe["subscriber_id"] == subscribe["subscriber_id"]
    assert unsubscribe["last_sent_seq"] == 2
    assert unsubscribe["subscriber_count"] == 0


def test_sse_event_stream_uses_last_event_id_as_resume_cursor() -> None:
    assert _resolve_since(1, "5") == 5
    assert _resolve_since(5, "1") == 1
    assert _resolve_since(5, "not-a-number") == 5
    assert _resolve_since(5, "-1") == 5


def test_live_sse_last_event_id_takes_precedence_over_since_for_gap_detection(
    monkeypatch,
) -> None:
    app = create_app(_settings())
    stream = app.state.manager.get_event_stream("app")
    for index in range(1005):
        stream.publish("item", {"index": index})

    captured: dict[str, object] = {}

    def fake_sse_response(
        stream,
        *,
        since,
        requested_since=None,
        replay_events=None,
        log_context=None,
        shutdown_event=None,
    ):
        captured["since"] = since
        captured["requested_since"] = requested_since
        captured["oldest_seq"] = stream.snapshot()[0]["seq"]
        captured["log_context"] = log_context
        from fastapi.responses import JSONResponse

        return JSONResponse({"ok": True})

    from pbi_agent.web.api.routes import events as events_route

    monkeypatch.setattr(events_route, "_sse_response", fake_sse_response)

    with TestClient(app) as client:
        response = client.get(
            "/api/events/app",
            params={"since": 1005},
            headers={"Last-Event-ID": "1"},
        )

    assert response.status_code == 200
    assert captured["since"] == 1
    assert captured["requested_since"] == 1
    assert captured["oldest_seq"] == 6


def test_sse_event_stream_reports_cursor_too_old_when_memory_history_has_gap() -> None:
    app = create_app(_settings())
    manager = app.state.manager
    stream = manager.get_event_stream("app")

    for index in range(1005):
        stream.publish("item", {"index": index})

    async def collect() -> dict[str, object]:
        iterator = _iter_sse_events(stream, since=1, requested_since=1)
        try:
            await anext(iterator)
            return _decode_sse_payload(await anext(iterator))
        finally:
            await iterator.aclose()

    event = asyncio.run(collect())

    assert event["type"] == "server.replay_incomplete"
    assert event["payload"]["reason"] == "cursor_too_old"
    assert event["payload"]["requested_since"] == 1
    assert event["payload"]["resolved_since"] == 1
    assert event["payload"]["oldest_available_seq"] == 6
    assert event["payload"]["latest_seq"] == 1005
    assert event["payload"]["snapshot_required"] is True


def test_sse_event_stream_logs_replay_incomplete_once(caplog) -> None:
    caplog.set_level(logging.INFO, logger="pbi_agent.web.api.routes.events")
    app = create_app(_settings())
    stream = app.state.manager.get_event_stream("app")

    for index in range(1005):
        stream.publish("item", {"index": index})

    async def collect() -> dict[str, object]:
        iterator = _iter_sse_events(
            stream,
            since=1,
            requested_since=1,
            log_context={"endpoint": "stream", "stream_kind": "app"},
        )
        try:
            await anext(iterator)
            return _decode_sse_payload(await anext(iterator))
        finally:
            await iterator.aclose()

    event = asyncio.run(collect())
    records = [
        record.pbi_sse for record in caplog.records if hasattr(record, "pbi_sse")
    ]
    incomplete_records = [
        record for record in records if record["action"] == "replay_incomplete"
    ]

    assert event["type"] == "server.replay_incomplete"
    assert len(incomplete_records) == 1
    incomplete = incomplete_records[0]
    assert incomplete["reason"] == "cursor_too_old"
    assert incomplete["snapshot_required"] is True
    assert incomplete["requested_since"] == 1
    assert incomplete["resolved_since"] == 1
    assert incomplete["oldest_available_seq"] == 6
    assert incomplete["latest_seq"] == 1005
    assert {record["action"] for record in records} == {
        "subscribe",
        "replay_incomplete",
        "unsubscribe",
    }


def test_sse_event_stream_reports_impossible_cursor_ahead_of_latest() -> None:
    app = create_app(_settings())
    manager = app.state.manager
    stream = manager.get_event_stream("app")
    stream.publish("item", {})

    async def collect() -> dict[str, object]:
        iterator = _iter_sse_events(stream, since=99, requested_since=99)
        try:
            await anext(iterator)
            return _decode_sse_payload(await anext(iterator))
        finally:
            await iterator.aclose()

    event = asyncio.run(collect())

    assert event["type"] == "server.replay_incomplete"
    assert event["payload"]["reason"] == "cursor_ahead"
    assert event["payload"]["requested_since"] == 99
    assert event["payload"]["resolved_since"] == 99
    assert event["payload"]["latest_seq"] == 1
    assert event["payload"]["snapshot_required"] is True


def test_live_event_sse_replays_persisted_events_when_memory_snapshot_is_empty(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with TestClient(app):
        created = app.state.manager.create_live_session()
        live_session_id = created["live_session_id"]
        first = app.state.manager._publish_live_event(
            live_session_id,
            "wait_state",
            {"active": True, "message": "Persisted"},
        )

        event_stream = app.state.manager._live_sessions[live_session_id].event_stream
        with event_stream._lock:
            event_stream._events = []
        stream = app.state.manager.get_event_stream(live_session_id)
        replay_events = app.state.manager.get_event_stream_replay(
            live_session_id,
            since=int(first["seq"]) - 1,
        )

        async def collect() -> dict[str, object]:
            iterator = _iter_sse_events(
                stream,
                since=int(first["seq"]) - 1,
                replay_events=replay_events,
            )
            try:
                await anext(iterator)
                return _decode_sse_payload(await anext(iterator))
            finally:
                await iterator.aclose()

        event = asyncio.run(collect())

    assert event["seq"] == first["seq"]
    assert event["type"] == "wait_state"
    assert event["payload"]["message"] == "Persisted"


def test_event_stream_by_live_session_id_replays_persisted_web_run_after_restart(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    run_id = "ended-live-stream"

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Restart replay",
        )
        store.create_run_session(
            run_session_id=run_id,
            session_id=session_id,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id=None,
            profile_id=None,
            model="gpt-5.4",
            status="ended",
            kind="session",
            metadata={
                "source": "web",
                "directory": str(tmp_path).lower(),
                "workspace_root": str(tmp_path),
                "live_session_id": run_id,
            },
        )
        store.add_observability_event(
            run_session_id=run_id,
            session_id=session_id,
            step_index=-1,
            event_type="web_event",
            metadata={
                "type": "message_added",
                "payload": {
                    "live_session_id": run_id,
                    "session_id": session_id,
                    "item_id": "assistant-1",
                    "role": "assistant",
                    "content": "Restored",
                },
                "seq": 1,
                "created_at": "2026-05-04T00:00:00+00:00",
                "live_session_id": run_id,
                "session_id": session_id,
            },
        )

    app = create_app(_settings())

    with TestClient(app):
        stream = app.state.manager.get_event_stream(run_id)
        events = stream.snapshot()

    assert [event["seq"] for event in events] == [1]
    assert events[0]["type"] == "message_added"
    assert events[0]["payload"]["content"] == "Restored"


def test_sse_event_stream_unsubscribes_when_closed() -> None:
    app = create_app(_settings())
    manager = app.state.manager
    stream = manager.get_event_stream("app")
    stream.publish("test", {})

    async def open_and_close() -> None:
        iterator = _iter_sse_events(stream, since=0)
        await anext(iterator)
        await anext(iterator)
        await iterator.aclose()

    with patch.object(stream, "unsubscribe") as mock_unsubscribe:
        asyncio.run(open_and_close())

    mock_unsubscribe.assert_called_once()


def test_sse_iterator_stops_when_server_shutdown_event_is_set() -> None:
    app = create_app(_settings())
    stream = app.state.manager.get_event_stream("app")

    async def run() -> list[str]:
        shutdown_event = asyncio.Event()
        iterator = _iter_sse_events(stream, since=0, shutdown_event=shutdown_event)
        chunks = [await anext(iterator)]
        next_chunk = asyncio.ensure_future(anext(iterator))
        await asyncio.sleep(0)
        shutdown_event.set()
        try:
            chunks.append(await asyncio.wait_for(next_chunk, timeout=2))
        except StopAsyncIteration:
            pass
        async for chunk in iterator:
            chunks.append(chunk)
        return chunks

    chunks = asyncio.run(run())
    assert "server.connected" in chunks[0]
    assert stream.subscriber_count() == 0
