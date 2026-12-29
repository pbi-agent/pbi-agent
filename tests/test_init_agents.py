from __future__ import annotations

from pathlib import Path

import pytest

import pbi_agent.init_agents as init_agents

TEMPLATES = {
    "AGENTS.md": init_agents.AGENTS_TEMPLATE,
    "MEMORY.md": init_agents.MEMORY_TEMPLATE,
}


def _contents(workspace: Path) -> dict[str, str]:
    return {p.name: p.read_text(encoding="utf-8") for p in workspace.iterdir()}


def test_init_creates_agents_and_memory(tmp_path: Path) -> None:
    results = init_agents.init_workspace_files(workspace=tmp_path)

    assert "TODO.md" not in init_agents.AGENTS_TEMPLATE
    assert all(result.created and not result.overwritten for result in results)
    assert _contents(tmp_path) == TEMPLATES
    assert init_agents.format_init_results(results).splitlines() == [
        f"- Created {name} at {(tmp_path / name).resolve()}" for name in TEMPLATES
    ]


@pytest.mark.parametrize("existing", list(TEMPLATES))
def test_init_keeps_existing_file_and_creates_the_rest(
    tmp_path: Path, existing: str
) -> None:
    (tmp_path / existing).write_text("existing", encoding="utf-8")

    results = init_agents.init_workspace_files(workspace=tmp_path)
    rendered = init_agents.format_init_results(results)

    assert _contents(tmp_path) == {**TEMPLATES, existing: "existing"}
    assert f"Skipped {existing}" in rendered
    assert ("--force" in rendered) is (existing == "AGENTS.md")


def test_init_force_overwrites_only_agents_md(tmp_path: Path) -> None:
    for name in [*TEMPLATES, "TODO.md"]:
        (tmp_path / name).write_text("existing", encoding="utf-8")

    results = init_agents.init_workspace_files(workspace=tmp_path, force=True)
    rendered = init_agents.format_init_results(results)

    assert _contents(tmp_path) == {
        "AGENTS.md": init_agents.AGENTS_TEMPLATE,
        "TODO.md": "existing",
        "MEMORY.md": "existing",
    }
    assert "Overwrote AGENTS.md" in rendered
    assert "TODO.md" not in rendered
    assert "Skipped MEMORY.md" in rendered
