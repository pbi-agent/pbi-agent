from __future__ import annotations

import base64
import json
from pathlib import Path

from pbi_agent.cli import build_parser


def _args(*argv: str):
    return build_parser().parse_args(list(argv))


def _clear_runtime_env(monkeypatch) -> None:
    for name in [
        "PBI_AGENT_API_KEY",
        "PBI_AGENT_PROVIDER",
        "PBI_AGENT_MODEL",
        "PBI_AGENT_SUB_AGENT_MODEL",
        "PBI_AGENT_RESPONSES_URL",
        "PBI_AGENT_GENERIC_API_URL",
        "PBI_AGENT_GOOGLE_CLOUD_PROJECT",
        "PBI_AGENT_GOOGLE_CLOUD_LOCATION",
        "PBI_AGENT_GOOGLE_CLOUD_REGION",
        "PBI_AGENT_REASONING_EFFORT",
        "PBI_AGENT_REASONING_SUMMARY",
        "PBI_AGENT_MAX_TOOL_WORKERS",
        "PBI_AGENT_MAX_RETRIES",
        "PBI_AGENT_COMPACT_THRESHOLD",
        "PBI_AGENT_MAX_TOKENS",
        "PBI_AGENT_SERVICE_TIER",
        "PBI_AGENT_PROFILE_ID",
        "OPENAI_API_KEY",
        "XAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "GOOGLE_API_KEY",
        "GOOGLE_CLOUD_ACCESS_TOKEN",
        "GOOGLE_CLOUD_LOCATION",
        "GOOGLE_CLOUD_PROJECT",
        "GOOGLE_CLOUD_PROJECT_ID",
        "GOOGLE_CLOUD_REGION",
        "DEEPGRAM_API_KEY",
        "ELEVENLABS_API_KEY",
        "AZURE_OPENAI_API_KEY",
        "GITHUB_TOKEN",
        "GITHUB_COPILOT_API_KEY",
    ]:
        monkeypatch.delenv(name, raising=False)


def _jwt(payload: dict[str, object]) -> str:
    def encode(part: dict[str, object]) -> str:
        raw = json.dumps(part, separators=(",", ":")).encode("utf-8")
        return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")

    return f"{encode({'alg': 'none', 'typ': 'JWT'})}.{encode(payload)}."


def _write_command(root: Path, name: str, content: str) -> Path:
    commands_dir = root / ".agents" / "commands"
    commands_dir.mkdir(parents=True, exist_ok=True)
    path = commands_dir / name
    path.write_text(content, encoding="utf-8")
    return path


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
