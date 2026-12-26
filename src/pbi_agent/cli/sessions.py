from __future__ import annotations

import argparse
import json
import sys
from itertools import islice
from typing import Any

from pbi_agent.agent.session.shared import COMPACTION_MARKER, COMPACTION_SUMMARY_PREFIX
from pbi_agent.session_store import SessionStore
from pbi_agent.workspace_context import current_workspace_context


def _load_session_directory(session_id: str) -> str | None:  # pyright: ignore[reportUnusedFunction] - imported by CLI entrypoint
    """Return the folder the saved session works in, or ``None`` after an error."""
    try:
        store = SessionStore()
    except Exception as exc:
        print(f"Error: unable to open session store: {exc}", file=sys.stderr)
        return None

    with store:
        session = store.get_session(session_id)

    if session is None:
        print(f"Error: session '{session_id}' not found.", file=sys.stderr)
        return None
    return session.worktree_path or session.project_dir


def _conversation(store: SessionStore, args: argparse.Namespace) -> int:
    search = args.sessions_action == "search"
    session_id = args.session_id
    if session_id is not None and store.get_session(session_id) is None:
        print(f"Error: session '{session_id}' not found.", file=sys.stderr)
        return 1
    query = args.query.casefold() if search else ""
    if search and not query.strip():
        print("Error: search text cannot be blank.", file=sys.stderr)
        return 1
    directory = None
    if session_id is None and not args.all_dirs:
        directory = current_workspace_context().directory_key
    messages = store.iter_conversation_messages(
        directory=directory,
        session_id=session_id,
        newest_first=search,
    )
    matches = (
        message
        for message in messages
        if not (
            message["role"] == "assistant"
            and (
                message["content"] == COMPACTION_MARKER
                or message["content"].startswith(COMPACTION_SUMMARY_PREFIX)
            )
        )
        and (not search or query in message["content"].casefold())
    )
    rows: list[dict[str, Any]] = list(
        islice(matches, args.limit if search and args.limit >= 0 else None)
    )
    if not search and session_id is not None and args.include_tools:
        for tool in store.list_session_tools(session_id):
            tool["input"] = json.loads(tool.pop("tool_input_json") or "null")
            tool["output"] = json.loads(tool.pop("tool_output_json") or "null")
            rows.append({"role": "tool", "session_id": session_id, **tool})
        rows.sort(key=lambda row: row["created_at"])
    if args.json_output:
        print(json.dumps(rows, ensure_ascii=False))
    elif not rows:
        print("No matches found." if search else "No messages found.")
    else:
        for index, row in enumerate(rows):
            if index:
                print()
            if search:
                print(f"{row['session_id']}  {row['title']}")
            if row["role"] == "tool":
                print(
                    f"Tool: {row['tool_name']} {json.dumps(row['input'], ensure_ascii=False)}"
                )
                print(f"Result: {json.dumps(row['output'], ensure_ascii=False)}")
                if row["error_message"]:
                    print(f"Error: {row['error_message']}")
            else:
                print(f"{row['role'].title()}: {row['content']}")
    return 0


def _handle_sessions_command(args: argparse.Namespace) -> int:  # pyright: ignore[reportUnusedFunction] - imported by CLI entrypoint

    try:
        store = SessionStore()
    except Exception as exc:
        print(f"Error: unable to open session store: {exc}", file=sys.stderr)
        return 1

    with store:
        if args.sessions_action in {"show", "search"}:
            return _conversation(store, args)
        if args.all_dirs:
            sessions = store.list_all_sessions(limit=args.limit)
        else:
            sessions = store.list_sessions(
                current_workspace_context().directory_key,
                limit=args.limit,
            )

    if args.json_output:
        print(
            json.dumps(
                [{"session_id": s.session_id, "title": s.title} for s in sessions],
                ensure_ascii=False,
            )
        )
        return 0

    if not sessions:
        print("No sessions found.")
        return 0

    if args.sessions_action == "list":
        for session in sessions:
            print(f"{session.session_id}  {session.title}")
        return 0

    header = (
        f"{'ID':<34} {'Provider':<12} {'Model':<24} "
        f"{'Title':<24} {'Tokens':>10} {'Cost':>8} {'Updated'}"
    )
    print(header)
    print("-" * len(header))
    for s in sessions:
        title = (s.title[:21] + "...") if len(s.title) > 24 else s.title
        updated = s.updated_at[:19].replace("T", " ")
        tokens = f"{s.total_tokens:,}" if s.total_tokens else "-"
        cost = f"${s.cost_usd:.4f}" if s.cost_usd else "-"
        print(
            f"{s.session_id:<34} {s.provider:<12} {s.model:<24} "
            f"{title:<24} {tokens:>10} {cost:>8} {updated}"
        )
    return 0
