from __future__ import annotations

import io
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
from rich.console import Console

from pbi_agent.maintenance import (
    BACKGROUND_CHECK_TIMEOUT_SECONDS,
    check_update_notice,
    render_update_notice,
    run_startup_maintenance,
)
from pbi_agent.self_update import UpdateCheckError, UpgradePlan
from pbi_agent.session_store import MessageImageAttachment, SessionStore
from pbi_agent.tools import raw_output
from pbi_agent.web import uploads


def _iso(days_ago: int) -> str:
    return (datetime.now(UTC) - timedelta(days=days_ago)).isoformat()


def test_purge_old_session_run_events_leases_and_preserves_kanban(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "sessions.db"
    with SessionStore(db_path) as store:
        old_session = store.create_session("/w", "openai", "gpt", "old")
        new_session = store.create_session("/w", "openai", "gpt", "new")
        old_run = store.create_run_session(
            run_session_id="old-run",
            session_id=old_session,
            agent_name=None,
            agent_type=None,
            provider="openai",
            provider_id=None,
            profile_id=None,
            model="gpt",
        )
        new_run = store.create_run_session(
            run_session_id="new-run",
            session_id=new_session,
            agent_name=None,
            agent_type=None,
            provider="openai",
            provider_id=None,
            profile_id=None,
            model="gpt",
        )
        store.add_message(old_session, "user", "old")
        store.add_message(new_session, "user", "new")
        store.add_observability_event(
            run_session_id=old_run,
            session_id=old_session,
            step_index=1,
            event_type="api",
            timestamp=_iso(40),
        )
        store.add_observability_event(
            run_session_id=new_run,
            session_id=new_session,
            step_index=1,
            event_type="api",
            timestamp=_iso(0),
        )
        task_id = store.create_kanban_task(
            directory="/w",
            title="keep",
            prompt="keep",
            stage="backlog",
            session_id=old_session,
        ).task_id
        store.acquire_web_manager_lease(
            "/old",
            owner_id="owner",
            stale_after_seconds=999999,
        )
        store._conn.execute(
            "UPDATE sessions SET updated_at = ? WHERE session_id = ?",
            (_iso(40), old_session),
        )
        store._conn.execute(
            "UPDATE run_sessions SET started_at = ? WHERE run_session_id = ?",
            (_iso(40), old_run),
        )
        store._conn.execute(
            "UPDATE web_manager_leases SET heartbeat_at = ? WHERE directory = ?",
            (_iso(40), "/old"),
        )
        store._conn.commit()

        result = store.purge_old_data(_iso(30))

        assert result["sessions"] == 1
        assert store.get_session(old_session) is None
        assert store.get_session(new_session) is not None
        assert store.get_run_session(old_run) is None
        assert store.get_run_session(new_run) is not None
        preserved_task = store.list_kanban_tasks("/w")[0]
        assert preserved_task.task_id == task_id
        assert preserved_task.session_id is None
        assert (
            store._conn.execute("SELECT COUNT(*) FROM web_manager_leases").fetchone()[0]
            == 0
        )


def test_purge_old_data_batches_large_id_lists(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("pbi_agent.storage.database._SQLITE_VARIABLE_BATCH_SIZE", 2)
    db_path = tmp_path / "sessions.db"
    with SessionStore(db_path) as store:
        old_session_ids: list[str] = []
        for index in range(5):
            session_id = store.create_session("/w", "openai", "gpt", f"old {index}")
            run_id = f"old-run-{index}"
            old_session_ids.append(session_id)
            store.create_run_session(
                run_session_id=run_id,
                session_id=session_id,
                agent_name=None,
                agent_type=None,
                provider="openai",
                provider_id=None,
                profile_id=None,
                model="gpt",
            )
            store.add_message(session_id, "user", "old")
            store.add_observability_event(
                run_session_id=run_id,
                session_id=session_id,
                step_index=1,
                event_type="api",
                timestamp=_iso(40),
            )
            store.create_kanban_task(
                directory="/w",
                title=f"old task {index}",
                prompt="keep",
                stage="backlog",
                session_id=session_id,
            )
        store._conn.execute(
            "UPDATE sessions SET updated_at = ?",
            (_iso(40),),
        )
        store._conn.execute(
            "UPDATE run_sessions SET started_at = ?",
            (_iso(40),),
        )
        store._conn.commit()

        new_session_id = store.create_session("/w", "openai", "gpt", "new")
        store.create_run_session(
            run_session_id="new-run",
            session_id=new_session_id,
            agent_name=None,
            agent_type=None,
            provider="openai",
            provider_id=None,
            profile_id=None,
            model="gpt",
        )
        store.add_message(new_session_id, "user", "new")
        store.add_observability_event(
            run_session_id="new-run",
            session_id=new_session_id,
            step_index=1,
            event_type="api",
            timestamp=_iso(0),
        )

        result = store.purge_old_data(_iso(30))

        assert result["sessions"] == 5
        assert result["messages"] == 5
        assert result["run_sessions"] == 5
        assert result["observability_events"] == 5
        assert all(
            store.get_session(session_id) is None for session_id in old_session_ids
        )
        assert store.get_session(new_session_id) is not None
        assert store._conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 1
        assert (
            store._conn.execute("SELECT COUNT(*) FROM run_sessions").fetchone()[0] == 1
        )
        assert (
            store._conn.execute("SELECT COUNT(*) FROM observability_events").fetchone()[
                0
            ]
            == 1
        )
        assert [task.session_id for task in store.list_kanban_tasks("/w")] == [
            None,
            None,
            None,
            None,
            None,
        ]


def test_upload_purge_preserves_referenced_and_deletes_old_orphans(
    tmp_path: Path,
) -> None:
    cutoff = datetime.now(UTC) - timedelta(days=30)
    keep = tmp_path / "keep.bin"
    old = tmp_path / "old.bin"
    stray = tmp_path / "stray.tmp"
    for path in (keep, old, stray):
        path.write_bytes(b"x")
        os.utime(path, (cutoff.timestamp() - 100, cutoff.timestamp() - 100))

    deleted = uploads.purge_old_unreferenced_uploads(
        cutoff=cutoff,
        referenced_upload_ids={"keep"},
        uploads_root=tmp_path,
    )

    assert deleted == 2
    assert keep.exists()
    assert not old.exists()
    assert not stray.exists()


def test_picker_uploads_expire_in_the_maintenance_folder(tmp_path: Path) -> None:
    cutoff = datetime.now(UTC) - timedelta(days=30)
    old, recent = [
        tmp_path
        / "web_uploads"
        / uploads.store_uploaded_file("data.csv", io.BytesIO(data))
        for data in (b"old", b"recent")
    ]
    os.utime(old, (cutoff.timestamp() - 1,) * 2)
    assert (
        uploads.purge_old_unreferenced_uploads(
            cutoff=cutoff, referenced_upload_ids=set()
        )
        == 1
    )
    assert not old.exists()
    assert recent.read_bytes() == b"recent"


def test_daily_maintenance_runs_once_and_checks_update(
    tmp_path: Path, monkeypatch
) -> None:
    db_path = tmp_path / "sessions.db"
    config_path = tmp_path / "config.json"
    uploads_root = tmp_path / "uploads"
    uploads_root.mkdir()
    old_upload = uploads_root / "orphan.bin"
    old_upload.write_bytes(b"x")
    cutoff = (datetime.now(UTC) - timedelta(days=31)).timestamp()
    os.utime(old_upload, (cutoff, cutoff))

    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))
    monkeypatch.setenv("PBI_AGENT_INTERNAL_CONFIG_PATH", str(config_path))
    monkeypatch.setattr(uploads, "_UPLOADS_ROOT", uploads_root)
    notice = "Update available: pbi-agent 1.0.0 -> 1.2.0.\nRun: pbi-agent upgrade"
    with (
        patch(
            "pbi_agent.maintenance.check_update_notice", return_value=notice
        ) as check,
        patch("sys.stderr", io.StringIO()) as stderr,
    ):
        first = run_startup_maintenance()
        second = run_startup_maintenance()

    output = stderr.getvalue()
    assert first.ran is True
    assert first.update_notice == notice
    assert second.ran is False
    assert check.call_count == 1
    assert output.count("Update available") >= 1
    assert output.count("pbi-agent 1.0.0 -> 1.2.0") == 1
    assert output.count("pbi-agent upgrade") >= 1
    assert not old_upload.exists()


def test_daily_maintenance_can_defer_update_notice_rendering(
    tmp_path: Path, monkeypatch
) -> None:
    db_path = tmp_path / "sessions.db"
    config_path = tmp_path / "config.json"
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))
    monkeypatch.setenv("PBI_AGENT_INTERNAL_CONFIG_PATH", str(config_path))
    notice = "Update available: pbi-agent 1.0.0 -> 1.2.0.\nRun: pbi-agent upgrade"
    with (
        patch("pbi_agent.maintenance.check_update_notice", return_value=notice),
        patch("sys.stderr", io.StringIO()) as stderr,
    ):
        result = run_startup_maintenance(render_notice=False)

    assert result.ran is True
    assert result.update_notice == notice
    assert stderr.getvalue() == ""


def test_daily_maintenance_can_skip_update_check(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(tmp_path / "sessions.db"))
    with patch("pbi_agent.maintenance.check_update_notice") as check:
        result = run_startup_maintenance(check_updates=False)

    assert result.ran is True
    assert result.update_notice is None
    check.assert_not_called()


def _pypi_returns(version: str | None):
    def fake(*, timeout: float = 10) -> str:
        assert timeout == BACKGROUND_CHECK_TIMEOUT_SECONDS
        if version is None:
            raise UpdateCheckError("offline")
        return version

    return fake


@pytest.mark.parametrize(
    ("command", "manual_hint", "expected_hint"),
    [
        (
            ("uv", "tool", "upgrade"),
            "Run: uv tool upgrade pbi-agent",
            "Run: pbi-agent upgrade",
        ),
        (
            None,
            "Update your source checkout and reinstall it.",
            "Update your source checkout and reinstall it.",
        ),
    ],
)
def test_update_notice_uses_install_aware_hint(
    monkeypatch,
    command: tuple[str, ...] | None,
    manual_hint: str,
    expected_hint: str,
) -> None:
    monkeypatch.setattr("pbi_agent.maintenance.__version__", "1.0.0")
    monkeypatch.setattr(
        "pbi_agent.maintenance.latest_pypi_version", _pypi_returns("1.2.0")
    )
    plan = UpgradePlan(installer="uv", command=command, manual_hint=manual_hint)
    monkeypatch.setattr("pbi_agent.maintenance.detect_upgrade_plan", lambda: plan)

    assert check_update_notice() == (
        f"Update available: pbi-agent 1.0.0 -> 1.2.0.\n{expected_hint}"
    )


@pytest.mark.parametrize("version", ["1.2.0", "1.0.0", None])
def test_update_notice_silent_for_equal_older_and_missing_versions(
    monkeypatch, version: str | None
) -> None:
    monkeypatch.setattr("pbi_agent.maintenance.__version__", "1.2.0")
    monkeypatch.setattr(
        "pbi_agent.maintenance.latest_pypi_version", _pypi_returns(version)
    )

    assert check_update_notice() is None


def test_render_update_notice_uses_rich_warning_panel() -> None:
    output = io.StringIO()
    console = Console(file=output, force_terminal=False, color_system=None, width=100)

    render_update_notice(
        "Update available: pbi-agent 1.0.0 -> 1.2.0.\nRun: pbi-agent upgrade",
        console=console,
    )

    rendered = output.getvalue()
    assert "Update available" in rendered
    assert "pbi-agent 1.0.0 -> 1.2.0" in rendered
    assert "pbi-agent upgrade" in rendered


def test_referenced_upload_ids_reads_messages_and_kanban(tmp_path: Path) -> None:
    attachment = MessageImageAttachment(
        upload_id="message-upload",
        name="image.png",
        mime_type="image/png",
        byte_count=1,
        preview_url="/api/uploads/message-upload",
    )
    with SessionStore(tmp_path / "sessions.db") as store:
        session_id = store.create_session("/w", "openai", "gpt")
        store.add_message(session_id, "user", "hi", image_attachments=[attachment])
        task = store.create_kanban_task(
            directory="/w",
            title="task",
            prompt="prompt",
            stage="backlog",
        )
        store._conn.execute(
            "UPDATE kanban_tasks SET image_attachments_json = ? WHERE task_id = ?",
            (json.dumps([{"upload_id": "task-upload"}]), task.task_id),
        )
        store._conn.commit()

        assert store.referenced_upload_ids() == {"message-upload", "task-upload"}


def test_daily_maintenance_purges_old_raw_shell_output_once_per_day(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(tmp_path / "sessions.db"))
    raw_dir = tmp_path / "shell-output"
    raw_dir.mkdir()
    monkeypatch.setattr(raw_output, "raw_output_dir", lambda: raw_dir)
    prefix, suffix = raw_output.RAW_OUTPUT_PREFIX, raw_output.RAW_OUTPUT_SUFFIX
    stale = raw_dir / f"{prefix}old{suffix}"
    fresh = raw_dir / f"{prefix}new{suffix}"
    for path in (stale, fresh):
        path.write_text("x")
    old = (datetime.now(UTC) - timedelta(hours=25)).timestamp()
    os.utime(stale, (old, old))

    first = run_startup_maintenance(check_updates=False)
    assert not stale.exists()
    stale.write_text("x")
    os.utime(stale, (old, old))
    second = run_startup_maintenance(check_updates=False)

    assert first.ran is True
    assert second.ran is False
    # Purged on the first daily run only; the second run is skipped.
    assert stale.exists()
    assert fresh.exists()
