import { setupSettingsPage, openSettingsTab } from "./SettingsPage.setup";
import userEvent from "@testing-library/user-event";
import { screen, waitFor, within } from "@testing-library/react";
import { SettingsPage } from "./SettingsPage";
import { renderWithProviders } from "../../test/render";
import {
  ApiError,
  fetchAgentCandidates,
  fetchConfigBootstrap,
  fetchKits,
  installKit,
  fetchSkillCandidates,
  installAgent,
  installSkill,
  setAllAgentsEnabled,
  setAllSkillsEnabled,
  setAgentEnabled,
  setSkillEnabled,
} from "../../api";

import { makeConfigBootstrap } from "./SettingsPage.fixtures";
describe("SettingsPage", () => {
  setupSettingsPage();

  it("shows agent cards with preview markdown", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        agents: [
          {
            id: "code-reviewer",
            name: "code-reviewer",
            description: "Review code changes",
            instructions: "# Agent Prompt\n\nReview code changes carefully.",
            path: ".agents/agents/code-reviewer.md",
            model_profile_id: "analysis",
            allowed_tools: ["read_media", "shell"],
            skills: ["fastapi", "shadcn"],
            commands: ["review"],
            sub_agents: ["confidence-checker", "fixer"],
            enabled: true,
          },
        ],
      }),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Agents");

    expect(await screen.findByText("code-reviewer")).toBeInTheDocument();
    expect(screen.getByText("Review code changes")).toBeInTheDocument();
    expect(screen.queryByText("Tools: read_media, shell")).not.toBeInTheDocument();
    expect(screen.queryByText("Skills: fastapi, shadcn")).not.toBeInTheDocument();
    expect(screen.queryByText("Commands: review")).not.toBeInTheDocument();
    expect(
      screen.queryByText("Sub-agents: confidence-checker, fixer"),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("Profile: analysis")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Preview code-reviewer" }));

    const dialog = await screen.findByRole("dialog", { name: "code-reviewer" });
    expect(within(dialog).getByText("Profile: analysis")).toBeInTheDocument();
    expect(within(dialog).getByText("Tools: read_media, shell")).toBeInTheDocument();
    expect(within(dialog).getByText("Skills: fastapi, shadcn")).toBeInTheDocument();
    expect(within(dialog).getByText("Commands: review")).toBeInTheDocument();
    expect(
      within(dialog).getByText("Sub-agents: confidence-checker, fixer"),
    ).toBeInTheDocument();
    expect(within(dialog).getByRole("heading", { name: "Agent Prompt" })).toBeInTheDocument();
    expect(within(dialog).getByText("Review code changes carefully.")).toBeInTheDocument();
  });

  it("toggles project agents individually and in bulk", async () => {
    const user = userEvent.setup();
    const agents = [
      {
        id: "code-reviewer",
        name: "code-reviewer",
        description: "Review code changes",
        instructions: "Review code changes carefully.",
        path: ".agents/agents/code-reviewer.md",
        model_profile_id: null,
        allowed_tools: null,
        skills: null,
        commands: null,
        sub_agents: null,
        enabled: true,
      },
    ];
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({ agents }),
    );
    vi.mocked(setAgentEnabled).mockResolvedValue({
      agents: [{ ...agents[0], enabled: false }],
      config_revision: "rev-2",
    });
    vi.mocked(setAllAgentsEnabled).mockResolvedValue({
      agents: [{ ...agents[0], enabled: true }],
      config_revision: "rev-3",
    });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Agents");
    await user.click(await screen.findByRole("switch", { name: "Disable code-reviewer" }));
    await waitFor(() => expect(setAgentEnabled).toHaveBeenCalledWith("code-reviewer", false));

    await user.click(screen.getByRole("button", { name: "Enable all" }));
    await waitFor(() => expect(setAllAgentsEnabled).toHaveBeenCalledWith(true));
  });

  it("does not fetch agent candidates until the add agent dialog opens", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Agents");

    expect(await screen.findByText("Project Agents")).toBeInTheDocument();
    expect(
      screen.getByText("Installed sub-agents from .agents/agents"),
    ).toBeInTheDocument();
    expect(
      screen.queryByText(/New sessions see installed agents immediately/),
    ).not.toBeInTheDocument();
    expect(fetchAgentCandidates).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Add Agent" }));

    await waitFor(() => expect(fetchAgentCandidates).toHaveBeenCalledWith(null));
  });

  it("loads default agent candidates when opening Add Agent", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Agents");
    await user.click(await screen.findByRole("button", { name: "Add Agent" }));

    const dialog = await screen.findByRole("dialog", { name: "Add Project Agent" });
    expect(await within(dialog).findByText("repo-reviewer")).toBeInTheDocument();
    expect(fetchAgentCandidates).toHaveBeenCalledWith(null);
  });

  it("installs a selected agent, refetches settings, and keeps the dialog open", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap)
      .mockResolvedValueOnce(makeConfigBootstrap())
      .mockResolvedValue(
        makeConfigBootstrap({
          config_revision: "rev-2",
          agents: [
            {
              id: "repo-reviewer",
              name: "repo-reviewer",
              description: "Review repository changes",
              instructions: "Review repository changes.",
              path: ".agents/agents/repo-reviewer.md",
              model_profile_id: null,
              allowed_tools: null,
              skills: null,
              commands: null,
              sub_agents: null,
              enabled: true,
            },
          ],
        }),
      );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Agents");
    await user.click(await screen.findByRole("button", { name: "Add Agent" }));
    const dialog = await screen.findByRole("dialog", { name: "Add Project Agent" });
    await within(dialog).findByText("repo-reviewer");
    await user.click(within(dialog).getByRole("button", { name: "Install" }));

    await waitFor(() =>
      expect(installAgent).toHaveBeenCalledWith({
        source: "https://github.com/pbi-agent/agents",
        agent_name: "repo-reviewer",
      }),
    );
    await waitFor(() => expect(fetchConfigBootstrap).toHaveBeenCalledTimes(2));
    expect(
      await screen.findByRole("button", { name: /^Preview repo.reviewer$/i, hidden: true }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("dialog", { name: "Add Project Agent" }),
    ).toBeInTheDocument();
    expect(await within(dialog).findByText("Installed")).toBeInTheDocument();
  });

  it("reveals Replace existing on agent install conflict and retries with force", async () => {
    const user = userEvent.setup();
    vi.mocked(installAgent)
      .mockRejectedValueOnce(new ApiError("Agent already installed", 409))
      .mockResolvedValueOnce({
        installed: {
          agent_name: "repo-reviewer",
          install_path: ".agents/agents/repo-reviewer.md",
          source: "https://github.com/pbi-agent/agents",
          ref: null,
          subpath: null,
        },
        agents: [
          {
            id: "repo-reviewer",
            name: "repo-reviewer",
            description: "Review repository changes",
            instructions: "Review repository changes.",
            path: ".agents/agents/repo-reviewer.md",
            model_profile_id: null,
            allowed_tools: null,
            skills: null,
            commands: null,
            sub_agents: null,
            enabled: true,
          },
        ],
        config_revision: "rev-2",
      });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Agents");
    await user.click(await screen.findByRole("button", { name: "Add Agent" }));
    const dialog = await screen.findByRole("dialog", { name: "Add Project Agent" });
    await within(dialog).findByText("repo-reviewer");
    await user.click(within(dialog).getByRole("button", { name: "Install" }));

    expect(await within(dialog).findByText("Agent already installed")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Replace existing" }));

    await waitFor(() =>
      expect(installAgent).toHaveBeenLastCalledWith({
        source: "https://github.com/pbi-agent/agents",
        agent_name: "repo-reviewer",
        force: true,
      }),
    );
  });

  it("browses agent candidates from a custom source", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchAgentCandidates)
      .mockResolvedValueOnce({
        source: "https://github.com/pbi-agent/agents",
        ref: null,
        candidates: [],
      })
      .mockResolvedValueOnce({
        source: "owner/private-repo",
        ref: "main",
        candidates: [
          {
            agent_name: "private-reviewer",
            description: "Private reviewer",
            model_profile_id: null,
            subpath: "agents/private-reviewer.md",
            installed: false,
          },
        ],
      });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Agents");
    await user.click(await screen.findByRole("button", { name: "Add Agent" }));
    const dialog = await screen.findByRole("dialog", { name: "Add Project Agent" });
    await waitFor(() => expect(fetchAgentCandidates).toHaveBeenCalledWith(null));

    await user.type(
      within(dialog).getByLabelText("Custom source"),
      "owner/private-repo",
    );
    await user.click(within(dialog).getByRole("button", { name: "Browse" }));

    await waitFor(() =>
      expect(fetchAgentCandidates).toHaveBeenLastCalledWith("owner/private-repo"),
    );
    expect(await within(dialog).findByText("private-reviewer")).toBeInTheDocument();
  });

  it("shows skill cards with preview markdown", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        skills: [
          {
            id: "focus",
            name: "focus",
            description: "Keep implementation focused",
            instructions: "# Focus Skill\n\nKeep implementation focused.\n\n- Scope\n- Verify",
            path: ".agents/skills/focus/SKILL.md",
            enabled: true,
          },
        ],
      }),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Skills");

    expect(await screen.findByText("focus")).toBeInTheDocument();
    expect(screen.getByText("Keep implementation focused")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Preview focus" }));

    const dialog = await screen.findByRole("dialog", { name: "focus" });
    expect(within(dialog).getByRole("heading", { name: "Focus Skill" })).toBeInTheDocument();
    expect(within(dialog).getByText("Keep implementation focused.")).toBeInTheDocument();
    expect(within(dialog).getByText("Scope")).toBeInTheDocument();
  });

  it("toggles individual and all skill enabled state", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        skills: [
          {
            id: "focus",
            name: "focus",
            description: "Keep implementation focused",
            instructions: "# Focus Skill",
            path: ".agents/skills/focus/SKILL.md",
            enabled: true,
          },
        ],
      }),
    );
    vi.mocked(setSkillEnabled).mockResolvedValue({
      skills: [
        {
          id: "focus",
          name: "focus",
          description: "Keep implementation focused",
          instructions: "# Focus Skill",
          path: ".agents/skills/focus/SKILL.md",
          enabled: false,
        },
      ],
      config_revision: "rev-2",
    });
    vi.mocked(setAllSkillsEnabled).mockResolvedValue({
      skills: [
        {
          id: "focus",
          name: "focus",
          description: "Keep implementation focused",
          instructions: "# Focus Skill",
          path: ".agents/skills/focus/SKILL.md",
          enabled: true,
        },
      ],
      config_revision: "rev-3",
    });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Skills");
    await user.click(await screen.findByRole("switch", { name: "Disable focus" }));
    await waitFor(() => expect(setSkillEnabled).toHaveBeenCalledWith("focus", false));
    await user.click(screen.getByRole("button", { name: "Enable all" }));
    await waitFor(() => expect(setAllSkillsEnabled).toHaveBeenCalledWith(true));
  });

  it("loads kits only when Add Kit opens and lets users retry the catalog", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchKits)
      .mockRejectedValueOnce(new Error("Catalog unavailable"))
      .mockResolvedValueOnce({ kits: [] });
    renderWithProviders(<SettingsPage />);
    await openSettingsTab(user, "Kits");
    const add = await screen.findByRole("button", { name: "Add Kit" });
    expect(fetchKits).not.toHaveBeenCalled();
    await user.click(add);
    await user.click(await screen.findByRole("button", { name: "Retry" }));
    expect(await screen.findByText("No kits available")).toBeInTheDocument();
    expect(installKit).not.toHaveBeenCalled();
  });

  it("blocks unsupported kits and requires a new review after conflicts change", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchKits).mockResolvedValue({ kits: [{ name: "coding", description: "Tools" }] });
    vi.mocked(installKit)
      .mockResolvedValueOnce({ revision: "old", applied: false, items: [
        { kind: "command", name: "ship", action: "skip" },
      ] })
      .mockRejectedValueOnce(new ApiError("Kit changed", 409))
      .mockResolvedValueOnce({ revision: "new", applied: false, items: [
        { kind: "command", name: "invalid.md", action: "unsupported" },
      ] });
    renderWithProviders(<SettingsPage />);
    await openSettingsTab(user, "Kits");
    await user.click(await screen.findByRole("button", { name: "Add Kit" }));
    await user.click(await screen.findByRole("button", { name: "Preview coding" }));
    const toggle = await screen.findByRole("switch", { name: "Overwrite conflicting items" });
    expect(screen.getByRole("button", { name: "Install kit" })).toBeDisabled();
    await user.click(toggle);
    await user.click(screen.getByRole("button", { name: "Install kit" }));
    await user.click(await screen.findByRole("button", { name: "Refresh preview" }));
    expect(await screen.findByText(/no supported items to install/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Install kit" })).toBeDisabled();
  });

  it("previews kits without writing and only overwrites conflicts on request", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchKits).mockResolvedValue({
      kits: [{ name: "coding", description: "Coding tools" }],
    });
    vi.mocked(installKit).mockImplementation(({ dry_run, force }) => Promise.resolve({
      revision: "reviewed",
      applied: !dry_run,
      items: [
        { kind: "skill", name: "review", action: "install" },
        { kind: "command", name: "ship", action: force ? "replace" : "skip" },
      ],
    }));
    renderWithProviders(<SettingsPage />);
    await openSettingsTab(user, "Kits");
    await user.click(await screen.findByRole("button", { name: "Add Kit" }));
    expect(await screen.findByRole("dialog", { name: "Add Project Kit" })).toBeInTheDocument();
    const preview = await screen.findByRole("button", { name: "Preview coding" });
    await user.click(preview);
    expect(await screen.findByText("Conflict, will skip")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(installKit).toHaveBeenCalledTimes(1);
    expect(installKit).toHaveBeenCalledWith({ kit_name: "coding", dry_run: true });
    await user.click(await screen.findByRole("button", { name: "Preview coding" }));
    expect(screen.getAllByRole("dialog")).toHaveLength(1);
    await user.click(await screen.findByRole("switch", { name: "Overwrite conflicting items" }));
    await user.click(screen.getByRole("button", { name: "Install kit" }));
    expect(await screen.findByText("Overwritten")).toBeInTheDocument();
    expect(screen.getByText("Added")).toBeInTheDocument();
    expect(installKit).toHaveBeenLastCalledWith({ kit_name: "coding", dry_run: false, force: true, revision: "reviewed" });
  });

  it("does not fetch skill candidates until the add skill dialog opens", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Skills");

    expect(await screen.findByText("Project Skills")).toBeInTheDocument();
    expect(
      screen.getByText("Installed Agent Skills from .agents/skills"),
    ).toBeInTheDocument();
    expect(
      screen.queryByText(/New sessions see installed skills immediately/),
    ).not.toBeInTheDocument();
    expect(fetchSkillCandidates).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Add Skill" }));

    await waitFor(() => expect(fetchSkillCandidates).toHaveBeenCalledWith(null));
  });

  it("loads default skill candidates when opening Add Skill", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Skills");
    await user.click(await screen.findByRole("button", { name: "Add Skill" }));

    const dialog = await screen.findByRole("dialog", { name: "Add Project Skill" });
    expect(await within(dialog).findByText("repo-review")).toBeInTheDocument();
    expect(fetchSkillCandidates).toHaveBeenCalledWith(null);
  });

  it("installs a selected skill, refetches settings, and keeps the dialog open", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap)
      .mockResolvedValueOnce(makeConfigBootstrap())
      .mockResolvedValue(
        makeConfigBootstrap({
          config_revision: "rev-2",
          skills: [
            {
              id: "repo-review",
              name: "repo-review",
              description: "Review repository changes",
              instructions: "# repo-review\n\nReview repository changes.",
              path: ".agents/skills/repo-review/SKILL.md",
              enabled: true,
            },
          ],
        }),
      );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Skills");
    await user.click(await screen.findByRole("button", { name: "Add Skill" }));
    const dialog = await screen.findByRole("dialog", { name: "Add Project Skill" });
    await within(dialog).findByText("repo-review");
    await user.click(within(dialog).getByRole("button", { name: "Install" }));

    await waitFor(() =>
      expect(installSkill).toHaveBeenCalledWith({
        source: "https://github.com/pbi-agent/skills",
        skill_name: "repo-review",
      }),
    );
    await waitFor(() => expect(fetchConfigBootstrap).toHaveBeenCalledTimes(2));
    expect(
      await screen.findByRole("button", { name: /^Preview repo.review$/i, hidden: true }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("dialog", { name: "Add Project Skill" }),
    ).toBeInTheDocument();
    expect(await within(dialog).findByText("Installed")).toBeInTheDocument();
  });

  it("reveals Replace existing on skill install conflict and retries with force", async () => {
    const user = userEvent.setup();
    vi.mocked(installSkill)
      .mockRejectedValueOnce(new ApiError("Skill already installed", 409))
      .mockResolvedValueOnce({
        installed: {
          name: "repo-review",
          install_path: ".agents/skills/repo-review",
          source: "https://github.com/pbi-agent/skills",
          ref: null,
          subpath: null,
        },
        skills: [
          {
            id: "repo-review",
            name: "repo-review",
            description: "Review repository changes",
            instructions: "# repo-review\n\nReview repository changes.",
            path: ".agents/skills/repo-review/SKILL.md",
            enabled: true,
          },
        ],
        config_revision: "rev-2",
      });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Skills");
    await user.click(await screen.findByRole("button", { name: "Add Skill" }));
    const dialog = await screen.findByRole("dialog", { name: "Add Project Skill" });
    await within(dialog).findByText("repo-review");
    await user.click(within(dialog).getByRole("button", { name: "Install" }));

    expect(await within(dialog).findByText("Skill already installed")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Replace existing" }));

    await waitFor(() =>
      expect(installSkill).toHaveBeenLastCalledWith({
        source: "https://github.com/pbi-agent/skills",
        skill_name: "repo-review",
        force: true,
      }),
    );
  });

  it("browses skill candidates from a custom source", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchSkillCandidates)
      .mockResolvedValueOnce({
        source: "https://github.com/pbi-agent/skills",
        ref: null,
        candidates: [],
      })
      .mockResolvedValueOnce({
        source: "owner/private-repo",
        ref: "main",
        candidates: [
          {
            name: "private-skill",
            description: "Private workflow",
            subpath: "skills/private-skill",
            installed: false,
          },
        ],
      });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Skills");
    await user.click(await screen.findByRole("button", { name: "Add Skill" }));
    const dialog = await screen.findByRole("dialog", { name: "Add Project Skill" });
    await waitFor(() => expect(fetchSkillCandidates).toHaveBeenCalledWith(null));

    await user.type(
      within(dialog).getByLabelText("Custom source"),
      "owner/private-repo",
    );
    await user.click(within(dialog).getByRole("button", { name: "Browse" }));

    await waitFor(() =>
      expect(fetchSkillCandidates).toHaveBeenLastCalledWith("owner/private-repo"),
    );
    expect(await within(dialog).findByText("private-skill")).toBeInTheDocument();
  });
});
