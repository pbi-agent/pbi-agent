from __future__ import annotations

import base64
import json
import time
from pathlib import Path

from fastapi.testclient import TestClient

from pbi_agent.cli import build_parser
from pbi_agent.config import Settings


def _settings() -> Settings:
    return Settings(api_key="test-key", provider="openai", model="gpt-5.4")


def _runtime_args(*argv: str):
    return build_parser().parse_args(list(argv))


def _write_command(
    root: Path,
    name: str,
    content: str,
    *,
    relative_dir: str = ".agents/commands",
) -> None:
    commands_dir = root / relative_dir
    commands_dir.mkdir(parents=True, exist_ok=True)
    if not content.lstrip().startswith("---"):
        content = _command_markdown(
            _title_from_slug(name),
            _description_from_markdown(content),
            content,
        )
    (commands_dir / f"{name}.md").write_text(content, encoding="utf-8")


def _command_markdown(
    name: str,
    description: str,
    instructions: str,
    *,
    model_profile_id: str | None = None,
) -> str:
    metadata = ["---", f"name: {name}", f"description: {description}"]
    if model_profile_id is not None:
        metadata.append(f"model_profile_id: {model_profile_id}")
    metadata.append("---")
    return "\n".join(metadata) + f"\n\n{instructions}"


def _title_from_slug(value: str) -> str:
    return " ".join(part.capitalize() for part in value.split("-") if part)


def _description_from_markdown(content: str) -> str:
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            heading = stripped.lstrip("#").strip()
            if heading:
                return heading
    return "Project command."


def _write_skill(
    root: Path,
    name: str,
    description: str,
    *,
    directory_name: str | None = None,
) -> Path:
    skill_dir = root / (directory_name or name)
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n\n# {name}\n",
        encoding="utf-8",
    )
    return skill_dir


def _write_agent(
    root: Path,
    name: str,
    description: str,
    prompt: str,
    *,
    model_profile_id: str | None = None,
    allowed_tools: str | None = None,
    skills: str | None = None,
    commands: str | None = None,
    sub_agents: str | None = None,
) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{name}.md"
    metadata = ["---", f"name: {name}", f"description: {description}"]
    if model_profile_id is not None:
        metadata.append(f"model_profile_id: {model_profile_id}")
    if allowed_tools is not None:
        metadata.append(f"allowed_tools: {allowed_tools}")
    if skills is not None:
        metadata.append(f"skills: {skills}")
    if commands is not None:
        metadata.append(f"commands: {commands}")
    if sub_agents is not None:
        metadata.append(f"sub_agents: {sub_agents}")
    metadata.append("---")
    path.write_text(
        "\n".join(metadata) + f"\n\n{prompt}\n",
        encoding="utf-8",
    )
    return path


def _write_default_commands(root: Path) -> None:
    _write_command(
        root, "implement", "# Implementation command\n\nImplement the change."
    )
    _write_command(root, "plan", "# Planning command\n\nPlan before coding.")
    _write_command(root, "review", "# Code review command\n\nReview the change.")


def _put_two_stage_board(client: TestClient) -> None:
    response = client.put(
        "/api/board/stages",
        json={
            "board_stages": [
                {"id": "backlog", "name": "Backlog"},
                {"id": "plan", "name": "Plan"},
            ]
        },
    )
    assert response.status_code == 200


def _start_task_session(
    client: TestClient, *, prompt: str = "Investigate"
) -> tuple[str, str]:
    create_response = client.post(
        "/api/tasks",
        json={"title": "Task A", "prompt": prompt, "stage": "plan"},
    )
    assert create_response.status_code == 200
    task_id = create_response.json()["task"]["task_id"]

    run_response = client.post(f"/api/tasks/{task_id}/run")
    assert run_response.status_code == 200
    session_id = run_response.json()["task"]["session_id"]
    assert isinstance(session_id, str)
    assert session_id
    return task_id, session_id


def _wait_for_first_task_status(client: TestClient, status: str) -> dict:
    deadline = time.monotonic() + 2
    while True:
        task = client.get("/api/tasks").json()["tasks"][0]
        if task["run_status"] == status:
            return task
        if time.monotonic() > deadline:
            raise AssertionError(f"task run did not reach {status!r} in time")
        time.sleep(0.01)


def _jwt(payload: dict[str, object]) -> str:
    def encode(part: dict[str, object]) -> str:
        raw = json.dumps(part, separators=(",", ":")).encode("utf-8")
        return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")

    return f"{encode({'alg': 'none', 'typ': 'JWT'})}.{encode(payload)}."


def _decode_sse_payload(raw: str) -> dict[str, object]:
    data_lines = [
        line.removeprefix("data: ")
        for line in raw.splitlines()
        if line.startswith("data: ")
    ]
    return json.loads("\n".join(data_lines))
