from __future__ import annotations

from pathlib import Path
from typing import Any

from pbi_agent.agent.sub_agent_discovery import ProjectSubAgent
from pbi_agent.agents.project_installer import ProjectAgentInstallResult
from pbi_agent.commands.project_installer import ProjectCommandInstallResult
from pbi_agent.config import CommandConfig
from pbi_agent.skills.project_catalog import ProjectSkillManifest
from pbi_agent.skills.project_installer import ProjectSkillInstallResult


class CatalogViewsMixin:
    _workspace_root: Path

    def _command_view(self, command: CommandConfig) -> dict[str, Any]:
        return {
            "id": command.id,
            "name": command.name,
            "slash_alias": command.slash_alias,
            "description": command.description,
            "instructions": command.instructions,
            "path": command.path,
            "model_profile_id": command.model_profile_id,
            "allowed_tools": (
                list(command.allowed_tools)
                if command.allowed_tools is not None
                else None
            ),
            "skills": list(command.skills) if command.skills is not None else None,
            "sub_agents": (
                list(command.sub_agents) if command.sub_agents is not None else None
            ),
        }

    def _command_install_result_view(
        self, result: ProjectCommandInstallResult
    ) -> dict[str, Any]:
        return {
            "command_id": result.command_id,
            "slash_alias": result.slash_alias,
            "install_path": self._relative_workspace_path(result.install_path),
            "source": result.source,
            "ref": result.ref,
            "subpath": result.subpath,
        }

    def _skill_view(
        self,
        skill: ProjectSkillManifest,
        *,
        enabled: bool,
    ) -> dict[str, Any]:
        return {
            "id": skill.name,
            "name": skill.name,
            "description": skill.description,
            "instructions": skill.instructions,
            "path": self._relative_workspace_path(skill.location),
            "enabled": enabled,
        }

    def _skill_install_result_view(
        self, result: ProjectSkillInstallResult
    ) -> dict[str, Any]:
        return {
            "name": result.name,
            "install_path": self._relative_workspace_path(result.install_path),
            "source": result.source,
            "ref": result.ref,
            "subpath": result.subpath,
        }

    def _agent_view(self, agent: ProjectSubAgent, *, enabled: bool) -> dict[str, Any]:
        return {
            "id": agent.name,
            "name": agent.name,
            "description": agent.description,
            "instructions": agent.system_prompt,
            "path": self._relative_workspace_path(agent.location),
            "model_profile_id": agent.model_profile_id,
            "allowed_tools": (
                list(agent.allowed_tools) if agent.allowed_tools is not None else None
            ),
            "skills": list(agent.skills) if agent.skills is not None else None,
            "commands": list(agent.commands) if agent.commands is not None else None,
            "sub_agents": (
                list(agent.sub_agents) if agent.sub_agents is not None else None
            ),
            "enabled": enabled,
        }

    def _agent_install_result_view(
        self, result: ProjectAgentInstallResult
    ) -> dict[str, Any]:
        return {
            "agent_name": result.agent_name,
            "install_path": self._relative_workspace_path(result.install_path),
            "source": result.source,
            "ref": result.ref,
            "subpath": result.subpath,
        }

    def _relative_workspace_path(self, path: Path) -> str:
        resolved_path = path.resolve()
        try:
            return resolved_path.relative_to(self._workspace_root.resolve()).as_posix()
        except ValueError:
            return resolved_path.as_posix()
