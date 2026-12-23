from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock

from pbi_agent.web.session import tasks
from pbi_agent.web.session.events import LIVE_ONLY_WEB_EVENT_KEY


def test_streaming_preview_does_not_update_task_summary(monkeypatch) -> None:
    store = Mock()
    store.__enter__ = Mock(return_value=store)
    store.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(tasks, "SessionStore", Mock(return_value=store))
    manager = SimpleNamespace(
        _publish_live_event=Mock(return_value={"seq": 0}),
        _publish_task_updated=Mock(),
    )
    manager._summary_for_task_live_event = lambda *args: (
        tasks.TasksMixin._summary_for_task_live_event(manager, *args)
    )

    def publish(payload):
        return tasks.TasksMixin._publish_task_live_event(
            manager, "live", "task", "message_added", payload
        )

    message = {"role": "assistant", "content": "Draft"}
    assert publish({**message, LIVE_ONLY_WEB_EVENT_KEY: True}) == {"seq": 0}
    store.update_kanban_task.assert_not_called()
    publish(message)
    store.update_kanban_task.assert_called_once_with(
        "task", last_result_summary="Draft"
    )
