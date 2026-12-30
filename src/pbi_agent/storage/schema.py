from __future__ import annotations

_SCHEMA = """\
CREATE TABLE IF NOT EXISTS todo_settings (id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS keep_awake_settings (id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS personal_memory_settings (
    id INTEGER PRIMARY KEY CHECK(id=1),
    enabled INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS personal_memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL,
    content TEXT NOT NULL,
    source TEXT NOT NULL,
    pinned INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    session_id    TEXT PRIMARY KEY,
    directory     TEXT NOT NULL,
    root_path     TEXT,
    worktree_path TEXT,
    schedule_id   TEXT,
    pinned INTEGER NOT NULL DEFAULT 0,
    schedule_continued INTEGER NOT NULL DEFAULT 0,
    provider      TEXT NOT NULL,
    provider_id   TEXT,
    model         TEXT NOT NULL DEFAULT '',
    profile_id    TEXT,
    previous_id   TEXT,
    title         TEXT NOT NULL DEFAULT '',
    total_tokens  INTEGER NOT NULL DEFAULT 0,
    input_tokens  INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd      REAL NOT NULL DEFAULT 0.0,
    is_fork       INTEGER NOT NULL DEFAULT 0,
    forked_from_session_id TEXT,
    forked_from_message_id INTEGER,
    fork_created_at TEXT,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tool_consents (
    session_id TEXT NOT NULL,
    tool TEXT NOT NULL,
    allowed INTEGER NOT NULL,
    PRIMARY KEY (session_id, tool)
);
-- The exact system prompt a session started with. Kept out of ``sessions`` so
-- that listing sessions does not load it.
CREATE TABLE IF NOT EXISTS session_prompts (
    session_id    TEXT PRIMARY KEY,
    system_prompt TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_directory ON sessions(directory);
CREATE INDEX IF NOT EXISTS idx_sessions_updated_at ON sessions(updated_at DESC);

CREATE TABLE IF NOT EXISTS child_conversations (
    id TEXT PRIMARY KEY, parent TEXT NOT NULL, owner TEXT NOT NULL,
    agent TEXT, name TEXT NOT NULL, messages TEXT NOT NULL,
    context_tokens INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'completed'
);
CREATE INDEX IF NOT EXISTS idx_child_parent ON child_conversations(parent);
CREATE TRIGGER IF NOT EXISTS delete_children AFTER DELETE ON sessions BEGIN
    DELETE FROM child_conversations WHERE parent=OLD.session_id;
END;

CREATE TABLE IF NOT EXISTS messages (
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id             TEXT NOT NULL REFERENCES sessions(session_id),
    role                   TEXT NOT NULL,
    content                TEXT NOT NULL DEFAULT '',
    provider_id            TEXT,
    profile_id             TEXT,
    file_paths_json        TEXT NOT NULL DEFAULT '[]',
    image_attachments_json TEXT NOT NULL DEFAULT '[]',
    is_local_command       INTEGER NOT NULL DEFAULT 0,
    prompt_context         TEXT NOT NULL DEFAULT '',
    turn_run_id            TEXT,
    created_at             TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_session_id ON messages(session_id, id);

CREATE TABLE IF NOT EXISTS run_sessions (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    run_session_id          TEXT NOT NULL UNIQUE,
    session_id              TEXT REFERENCES sessions(session_id),
    parent_run_session_id   TEXT,
    agent_name              TEXT,
    agent_type              TEXT,
    provider                TEXT,
    provider_id             TEXT,
    profile_id              TEXT,
    model                   TEXT,
    status                  TEXT NOT NULL,
    started_at              TEXT NOT NULL,
    ended_at                TEXT,
    total_duration_ms       INTEGER,
    input_tokens            INTEGER NOT NULL DEFAULT 0,
    cached_input_tokens     INTEGER NOT NULL DEFAULT 0,
    cache_write_tokens      INTEGER NOT NULL DEFAULT 0,
    cache_write_1h_tokens   INTEGER NOT NULL DEFAULT 0,
    output_tokens           INTEGER NOT NULL DEFAULT 0,
    reasoning_tokens        INTEGER NOT NULL DEFAULT 0,
    provider_total_tokens   INTEGER NOT NULL DEFAULT 0,
    estimated_cost_usd      REAL NOT NULL DEFAULT 0.0,
    total_tool_calls        INTEGER NOT NULL DEFAULT 0,
    total_api_calls         INTEGER NOT NULL DEFAULT 0,
    error_count             INTEGER NOT NULL DEFAULT 0,
    kind                    TEXT NOT NULL DEFAULT 'cli',
    task_id                 TEXT,
    project_dir             TEXT,
    last_event_seq          INTEGER NOT NULL DEFAULT 0,
    snapshot_json           TEXT NOT NULL DEFAULT '{}',
    exit_code               INTEGER,
    fatal_error             TEXT,
    metadata_json           TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_run_sessions_session_id
    ON run_sessions(session_id, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_run_sessions_parent_run_session_id
    ON run_sessions(parent_run_session_id);
CREATE INDEX IF NOT EXISTS idx_run_sessions_started_at
    ON run_sessions(started_at DESC);

CREATE TABLE IF NOT EXISTS observability_events (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    run_session_id        TEXT NOT NULL,
    session_id            TEXT,
    step_index            INTEGER NOT NULL,
    event_type            TEXT NOT NULL,
    timestamp             TEXT NOT NULL,
    duration_ms           INTEGER,
    provider              TEXT,
    model                 TEXT,
    url                   TEXT,
    request_config_json   TEXT,
    request_payload_json  TEXT,
    response_payload_json TEXT,
    tool_name             TEXT,
    tool_call_id          TEXT,
    tool_input_json       TEXT,
    tool_output_json      TEXT,
    tool_duration_ms      INTEGER,
    prompt_tokens         INTEGER,
    completion_tokens     INTEGER,
    total_tokens          INTEGER,
    cached_input_tokens   INTEGER,
    reasoning_tokens      INTEGER,
    status_code           INTEGER,
    success               INTEGER,
    error_message         TEXT,
    metadata_json         TEXT NOT NULL DEFAULT '{}'
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_observability_events_run_step
    ON observability_events(run_session_id, step_index);
CREATE INDEX IF NOT EXISTS idx_observability_events_session_id
    ON observability_events(session_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_observability_events_run_session_id
    ON observability_events(run_session_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_observability_events_event_type
    ON observability_events(event_type, timestamp);
CREATE INDEX IF NOT EXISTS idx_observability_events_timestamp
    ON observability_events(timestamp);

CREATE TABLE IF NOT EXISTS kanban_tasks (
    allow_browser_use INTEGER NOT NULL DEFAULT 0,
    task_id               TEXT PRIMARY KEY,
    directory             TEXT NOT NULL,
    title                 TEXT NOT NULL,
    prompt                TEXT NOT NULL DEFAULT '',
    stage                 TEXT NOT NULL,
    position              INTEGER NOT NULL DEFAULT 0,
    project_dir           TEXT NOT NULL DEFAULT '.',
    session_id            TEXT,
    model_profile_id      TEXT,
    run_status            TEXT NOT NULL DEFAULT 'idle',
    last_result_summary   TEXT NOT NULL DEFAULT '',
    created_at            TEXT NOT NULL,
    updated_at            TEXT NOT NULL,
    last_run_started_at   TEXT,
    last_run_finished_at  TEXT,
    image_attachments_json TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS idx_kanban_tasks_directory
    ON kanban_tasks(directory, stage, position, updated_at DESC);

CREATE TABLE IF NOT EXISTS kanban_stage_configs (
    directory         TEXT NOT NULL,
    stage_id          TEXT NOT NULL,
    name              TEXT NOT NULL,
    position          INTEGER NOT NULL,
    model_profile_id  TEXT,
    command_id           TEXT,
    auto_start        INTEGER NOT NULL DEFAULT 0,
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    PRIMARY KEY (directory, stage_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_kanban_stage_configs_position
    ON kanban_stage_configs(directory, position);

CREATE TABLE IF NOT EXISTS web_manager_leases (
    directory     TEXT PRIMARY KEY,
    owner_id      TEXT NOT NULL,
    heartbeat_at  TEXT NOT NULL,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS recent_workspaces (
    directory_key  TEXT PRIMARY KEY,
    root_path      TEXT NOT NULL,
    display_path   TEXT NOT NULL,
    is_sandbox     INTEGER NOT NULL DEFAULT 0,
    last_opened_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_recent_workspaces_last_opened
    ON recent_workspaces(last_opened_at DESC);

CREATE TABLE IF NOT EXISTS disabled_project_skills (
    directory  TEXT NOT NULL,
    skill_name TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (directory, skill_name)
);

CREATE TABLE IF NOT EXISTS disabled_project_agents (
    directory  TEXT NOT NULL,
    agent_name TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (directory, agent_name)
);

CREATE TABLE IF NOT EXISTS channel_configs (
    directory    TEXT NOT NULL,
    platform     TEXT NOT NULL,
    config_json  TEXT NOT NULL DEFAULT '{}',
    status       TEXT NOT NULL DEFAULT 'disabled',
    error        TEXT,
    updated_at   TEXT NOT NULL,
    PRIMARY KEY (directory, platform)
);

CREATE TABLE IF NOT EXISTS channel_session_mappings (
    directory      TEXT NOT NULL,
    platform       TEXT NOT NULL,
    source_key     TEXT NOT NULL,
    session_id     TEXT NOT NULL REFERENCES sessions(session_id),
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    PRIMARY KEY (directory, platform, source_key)
);

CREATE TABLE IF NOT EXISTS schedules (
    schedule_id      TEXT PRIMARY KEY,
    directory        TEXT NOT NULL,
    name             TEXT NOT NULL,
    prompt           TEXT NOT NULL,
    model_profile_id TEXT,
    cron             TEXT NOT NULL,
    enabled          INTEGER NOT NULL DEFAULT 1,
    allow_browser_use INTEGER NOT NULL DEFAULT 0,
    catch_up         INTEGER NOT NULL DEFAULT 1,
    max_minutes      INTEGER NOT NULL DEFAULT 60,
    next_run_at      TEXT,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_schedules_due
    ON schedules(directory, enabled, next_run_at);

CREATE TABLE IF NOT EXISTS schedule_runs (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id       TEXT NOT NULL UNIQUE,
    schedule_id  TEXT NOT NULL,
    owner        TEXT NOT NULL,
    reason       TEXT NOT NULL,
    status       TEXT NOT NULL,
    due_at       TEXT,
    created_at   TEXT NOT NULL,
    -- When a run from a terminal counts as lost.
    deadline_at  TEXT,
    started_at   TEXT,
    finished_at  TEXT,
    session_id   TEXT,
    profile_id   TEXT,
    model        TEXT,
    summary      TEXT NOT NULL DEFAULT '',
    error        TEXT
);
CREATE INDEX IF NOT EXISTS idx_schedule_runs_schedule
    ON schedule_runs(schedule_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_schedule_runs_session
    ON schedule_runs(session_id);

CREATE TABLE IF NOT EXISTS maintenance_state (
    name             TEXT PRIMARY KEY,
    last_run_date    TEXT NOT NULL,
    last_started_at  TEXT NOT NULL,
    last_finished_at TEXT,
    status           TEXT NOT NULL DEFAULT 'started'
);
"""
