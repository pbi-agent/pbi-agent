import {
  setupSettingsPage,
  InstallScenario,
  openSettingsTab,
  openSelectListbox,
  selectRadixOption,
} from "./SettingsPage.setup";
import userEvent from "@testing-library/user-event";
import { screen, waitFor, within } from "@testing-library/react";
import { SettingsPage } from "./SettingsPage";
import { renderWithProviders } from "../../test/render";
import {
  ApiError,
  createModelProfile,
  fetchAgentCandidates,
  fetchCommandCandidates,
  fetchConfigBootstrap,
  fetchProviderModels,
  fetchSkillCandidates,
  installAgent,
  installCommand,
  installSkill,
  setActiveModelProfile,
  updateModelProfile,
} from "../../api";

import { makeConfigBootstrap } from "./SettingsPage.fixtures";
describe("SettingsPage", () => {
  setupSettingsPage();

  it("fetches provider models when the profile modal opens and when the provider changes", async () => {
    const user = userEvent.setup();
    const bootstrap = makeConfigBootstrap({
      providers: [
        ...makeConfigBootstrap().providers,
        {
          id: "azure-main",
          name: "Azure Main",
          kind: "azure",
          auth_mode: "api_key",
          responses_url:
            "https://example-resource.openai.azure.com/openai/v1/responses",
          generic_api_url: null,
          google_cloud_project: null,
          google_cloud_location: null,
          secret_source: "env_var",
          secret_env_var: "AZURE_API_KEY",
          has_secret: true,
          supports_stt: false,
          auth_status: {
            auth_mode: "api_key",
            backend: null,
            session_status: "missing",
            has_session: false,
            can_refresh: false,
            account_id: null,
            email: null,
            plan_type: null,
            expires_at: null,
          },
        },
        {
          id: "xai-main",
          name: "xAI Main",
          kind: "xai",
          auth_mode: "api_key",
          responses_url: null,
          generic_api_url: null,
          google_cloud_project: null,
          google_cloud_location: null,
          secret_source: "env_var",
          secret_env_var: "XAI_API_KEY",
          has_secret: true,
          supports_stt: true,
          auth_status: {
            auth_mode: "api_key",
            backend: null,
            session_status: "missing",
            has_session: false,
            can_refresh: false,
            account_id: null,
            email: null,
            plan_type: null,
            expires_at: null,
          },
        },
      ],
      options: {
        ...makeConfigBootstrap().options,
        provider_kinds: ["openai", "azure", "xai"],
        provider_metadata: {
          ...makeConfigBootstrap().options.provider_metadata,
          xai: {
            label: "xAI",
            description: "Uses an xAI API key.",
            default_auth_mode: "api_key",
            auth_modes: ["api_key"],
            auth_mode_metadata: {
              api_key: {
                label: "API key",
                account_label: null,
                supported_methods: [],
              },
            },
            default_model: "grok-4.20",
            default_sub_agent_model: "grok-4.1-fast",
            default_responses_url: "https://api.x.ai/v1/responses",
            default_generic_api_url: null,
            supports_responses_url: true,
            supports_generic_api_url: false,
            supports_service_tier: false,
            supports_image_inputs: false,
            supports_model_profiles: true,
            supports_stt: false,
          },
        },
      },
    });
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(bootstrap);
    vi.mocked(fetchProviderModels)
      .mockResolvedValueOnce({
        provider_id: "openai-main",
        provider_kind: "openai",
        discovery_supported: true,
        manual_entry_required: false,
        models: [],
        error: null,
      })
      .mockResolvedValueOnce({
        provider_id: "xai-main",
        provider_kind: "xai",
        discovery_supported: true,
        manual_entry_required: false,
        models: [],
        error: null,
      })
      .mockResolvedValueOnce({
        provider_id: "azure-main",
        provider_kind: "azure",
        discovery_supported: false,
        manual_entry_required: true,
        models: [],
        error: null,
      });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model profiles");
    await user.click(await screen.findByRole("button", { name: "Add profile" }));
    await waitFor(() =>
      expect(fetchProviderModels).toHaveBeenCalledWith("openai-main"),
    );

    const providerSelect = screen.getByRole("combobox", { name: "Provider" });
    await selectRadixOption(user, providerSelect, "xAI Main (xAI)");

    await waitFor(() =>
      expect(fetchProviderModels).toHaveBeenCalledWith("xai-main"),
    );

    await selectRadixOption(user, providerSelect, "Azure Main (Azure)");

    await waitFor(() =>
      expect(fetchProviderModels).toHaveBeenCalledWith("azure-main"),
    );
    expect(await screen.findByPlaceholderText("Azure deployment name")).toBeInTheDocument();
  });

  it("uses the standard task form shell for the profile form", async () => {
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model profiles");
    await user.click(await screen.findByRole("button", { name: "Add profile" }));

    const dialog = screen.getByRole("dialog", { name: "Add profile" });
    expect(dialog.querySelector('[data-slot="dialog-title"]')).toHaveTextContent("Add profile");
    expect(dialog.querySelector("[data-form-dialog-body]")).not.toBeNull();
    expect(document.querySelector('input[name="profile-name"]')).toHaveAttribute(
      "data-settings-input",
    );
    expect(within(dialog).getByRole("combobox", { name: "Provider" })).toHaveAttribute(
      "data-settings-select",
    );
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveAttribute(
      "data-variant",
      "outline",
    );
    expect(screen.getByRole("button", { name: "Add profile" })).toHaveAttribute(
      "data-variant",
      "default",
    );
  });

  it("renders fetched provider models as dropdowns in the profile modal", async () => {
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model profiles");
    await user.click(await screen.findByRole("button", { name: "Add profile" }));

    await waitFor(() =>
      expect(fetchProviderModels).toHaveBeenCalledWith("openai-main"),
    );

    const dialog = screen.getByRole("dialog", { name: "Add profile" });
    const modelSelect = within(dialog).getByRole("combobox", { name: "Model" });
    const listbox = await openSelectListbox(user, modelSelect);
    expect(
      within(listbox).getByRole("option", { name: "GPT-5.4 (gpt-5.4)" }),
    ).toBeInTheDocument();
    expect(
      within(listbox).getByRole("option", {
        name: "GPT-5.4 mini (gpt-5.4-mini)",
      }),
    ).toBeInTheDocument();
  });

  it("uses the reasoning efforts of the selected model", async () => {
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model profiles");
    await user.click(await screen.findByRole("button", { name: "Add profile" }));
    await waitFor(() =>
      expect(fetchProviderModels).toHaveBeenCalledWith("openai-main"),
    );

    const reasoningSelect = screen.getByRole("combobox", {
      name: "Reasoning effort",
    });
    let listbox = await openSelectListbox(user, reasoningSelect);
    expect(
      within(listbox).getByRole("option", { name: "xhigh" }),
    ).toBeInTheDocument();
    expect(
      within(listbox).queryByRole("option", { name: "minimal" }),
    ).not.toBeInTheDocument();
    await user.keyboard("{Escape}");

    await selectRadixOption(
      user,
      screen.getByRole("combobox", { name: "Model" }),
      "GPT-5.4 mini (gpt-5.4-mini)",
    );

    listbox = await openSelectListbox(user, reasoningSelect);
    expect(
      within(listbox).getByRole("option", { name: "minimal" }),
    ).toBeInTheDocument();
    expect(
      within(listbox).queryByRole("option", { name: "xhigh" }),
    ).not.toBeInTheDocument();
    await user.keyboard("{Escape}");
  });

  it("stores OpenAI reasoning mode for models that support it", async () => {
    const user = userEvent.setup();
    vi.mocked(createModelProfile).mockResolvedValue({
      model_profile: makeConfigBootstrap().model_profiles[0],
      config_revision: "rev-2",
    });
    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model profiles");
    await user.click(await screen.findByRole("button", { name: "Add profile" }));
    await waitFor(() =>
      expect(fetchProviderModels).toHaveBeenCalledWith("openai-main"),
    );

    expect(
      screen.queryByRole("combobox", { name: "Reasoning mode" }),
    ).not.toBeInTheDocument();
    await user.type(
      document.querySelector<HTMLInputElement>('input[name="profile-name"]')!,
      "GPT-5.6 Pro",
    );
    await user.tab();
    await selectRadixOption(
      user,
      screen.getByRole("combobox", { name: "Model" }),
      "GPT-5.6 Sol (gpt-5.6-sol)",
    );

    await user.click(screen.getByRole("button", { name: "Advanced" }));
    const summary = screen.getByRole("combobox", { name: "Reasoning summary" });
    expect(summary).toHaveTextContent("Auto");
    await selectRadixOption(user, summary, "Detailed");
    const modeSelect = screen.getByRole("combobox", {
      name: "Reasoning mode",
    });
    const listbox = await openSelectListbox(user, modeSelect);
    expect(
      within(listbox).getByRole("option", { name: "standard" }),
    ).toBeInTheDocument();
    expect(
      within(listbox).getByRole("option", { name: "pro" }),
    ).toBeInTheDocument();
    await user.keyboard("{Escape}");
    await selectRadixOption(user, modeSelect, "pro");
    await user.click(screen.getByRole("button", { name: "Add profile" }));

    await waitFor(() =>
      expect(createModelProfile).toHaveBeenCalledWith(
        expect.objectContaining({
          model: "gpt-5.6-sol",
          reasoning_mode: "pro",
          reasoning_summary: "detailed",
        }),
        "rev-1",
      ),
    );
  });

  it("shows only the essential fields until Advanced is opened", async () => {
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model profiles");
    await user.click(await screen.findByRole("button", { name: "Add profile" }));
    const dialog = within(screen.getByRole("dialog", { name: "Add profile" }));
    await dialog.findByRole("combobox", { name: "Model" });

    expect(dialog.getAllByRole("combobox").map((el) => el.getAttribute("aria-label")))
      .toEqual(["Provider", "Model", "Reasoning effort"]);
    expect(dialog.getAllByRole("textbox")).toHaveLength(1);
    expect(dialog.queryByRole("spinbutton")).not.toBeInTheDocument();
    expect(dialog.queryByRole("switch")).not.toBeInTheDocument();
    expect(dialog.queryByRole("button", { name: "Custom value" })).not.toBeInTheDocument();

    const advanced = dialog.getByRole("button", { name: "Advanced" });
    expect(advanced).toHaveAttribute("aria-expanded", "false");
    await user.click(advanced);
    await user.type(dialog.getByLabelText("Max tokens"), "4096");
    expect(dialog.getByLabelText("shell")).toBeChecked();

    // Values entered in Advanced survive collapsing it.
    await user.click(advanced);
    expect(dialog.queryByLabelText("Max tokens")).not.toBeInTheDocument();
    await user.click(advanced);
    expect(dialog.getByLabelText("Max tokens")).toHaveValue(4096);
  });

  it("creates profiles without an ID or sub-agent model", async () => {
    const user = userEvent.setup();
    vi.mocked(createModelProfile).mockResolvedValue({
      model_profile: makeConfigBootstrap().model_profiles[0],
      config_revision: "rev-2",
    });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model profiles");
    await user.click(await screen.findByRole("button", { name: "Add profile" }));
    await waitFor(() =>
      expect(fetchProviderModels).toHaveBeenCalledWith("openai-main"),
    );

    await user.type(
      document.querySelector<HTMLInputElement>('input[name="profile-name"]')!,
      "Opus",
    );
    await user.tab();
    await selectRadixOption(
      user,
      screen.getByRole("combobox", { name: "Model" }),
      "GPT-5.4 (gpt-5.4)",
    );
    await user.click(screen.getByRole("button", { name: "Add profile" }));

    await waitFor(() =>
      expect(createModelProfile).toHaveBeenCalledWith(
        expect.objectContaining({
          model: "gpt-5.4",
          sub_agent_model: null,
          reasoning_summary: null,
        }),
        "rev-1",
      ),
    );
    expect(vi.mocked(createModelProfile).mock.calls[0][0]).not.toHaveProperty("id");
  });

  it("saves custom tool visibility for model profiles", async () => {
    const user = userEvent.setup();
    vi.mocked(createModelProfile).mockResolvedValue({
      model_profile: makeConfigBootstrap().model_profiles[0],
      config_revision: "rev-2",
    });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model profiles");
    await user.click(await screen.findByRole("button", { name: "Add profile" }));

    await user.type(
      document.querySelector<HTMLInputElement>('input[name="profile-name"]')!,
      "Read Web Shell",
    );
    await user.click(screen.getByRole("button", { name: "Advanced" }));
    expect(
      screen.queryByLabelText("Show all built-in tool groups"),
    ).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Web search")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Compact tail turns")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Tail token budget")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Tool output cap")).not.toBeInTheDocument();
    for (const name of ["shell", "read_media", "sub_agent"]) {
      expect(screen.getByLabelText(name)).toBeChecked();
    }
    expect(screen.queryByLabelText("ask_user")).not.toBeInTheDocument();
    for (const name of ["web_search", "read_web_url", "browser_use", "computer"]) {
      expect(screen.getByLabelText(name)).not.toBeChecked();
    }
    await user.click(screen.getByLabelText("web_search"));
    await user.click(screen.getByLabelText("browser_use"));
    await user.click(screen.getByLabelText("computer"));
    await user.click(screen.getByLabelText("sub_agent"));
    await user.click(screen.getByRole("button", { name: "Add profile" }));

    await waitFor(() =>
      expect(createModelProfile).toHaveBeenCalledWith(
        expect.objectContaining({
          allowed_tools: ["shell", "read_media", "web_search", "browser_use", "computer"],
        }),
        "rev-1",
      ),
    );
    const payload = vi.mocked(createModelProfile).mock.calls.at(-1)?.[0];
    expect(payload).not.toHaveProperty("compact_tail_turns");
    expect(payload).not.toHaveProperty("compact_preserve_recent_tokens");
    expect(payload).not.toHaveProperty("compact_tool_output_max_chars");
  });

  it("falls back to text input when provider model discovery fails", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchProviderModels).mockResolvedValue({
      provider_id: "openai-main",
      provider_kind: "openai",
      discovery_supported: true,
      manual_entry_required: true,
      models: [],
      error: {
        code: "auth_required",
        message: "Missing authentication for provider 'openai'.",
        status_code: null,
      },
    });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model profiles");
    await user.click(await screen.findByRole("button", { name: "Add profile" }));

    await screen.findByText("Missing authentication for provider 'openai'.");
    expect(document.querySelector('input[name="model"]')).not.toBeNull();
    expect(
      screen.queryByRole("combobox", { name: "Model" }),
    ).not.toBeInTheDocument();
  });

  it("keeps saved values that the form no longer edits or discovery does not return", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        model_profiles: [
          {
            ...makeConfigBootstrap().model_profiles[0],
            id: "legacy",
            name: "Legacy",
            model: "legacy-model",
            sub_agent_model: "legacy-sub-agent",
            reasoning_effort: "legacy-effort",
          },
        ],
      }),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model profiles");
    await screen.findByRole("button", { name: "Add profile" });
    await user.click(screen.getByRole("button", { name: "Edit Legacy" }));

    await waitFor(() =>
      expect(fetchProviderModels).toHaveBeenCalledWith("openai-main"),
    );

    expect(await screen.findByRole("combobox", { name: "Model" }))
      .toHaveTextContent("legacy-model (custom)");
    expect(screen.getByRole("combobox", { name: "Reasoning effort" }))
      .toHaveTextContent("legacy-effort (custom)");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(updateModelProfile).toHaveBeenCalledWith(
        "legacy",
        expect.objectContaining({
          model: "legacy-model",
          sub_agent_model: "legacy-sub-agent",
          reasoning_effort: "legacy-effort",
        }),
        "rev-1",
      ),
    );
  });

  it.each([
    { kind: "anthropic", model: "claude-opus-5", saved: "omitted", choices: ["Auto", "Summarized", "Omitted"], next: "Summarized" },
    { kind: "google", model: "gemini-helium", saved: null, choices: ["Auto", "None"], next: "None" },
  ] as const)("offers and saves $kind summary choices", async ({ kind, model, saved, choices, next }) => {
    const user = userEvent.setup();
    const base = makeConfigBootstrap();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue({
      ...base,
      providers: [{ ...base.providers[0], kind }],
      model_profiles: [{ ...base.model_profiles[0], model, reasoning_summary: saved }],
    });
    renderWithProviders(<SettingsPage />);
    await openSettingsTab(user, "Model profiles");
    await user.click(await screen.findByRole("button", { name: /^Edit / }));
    await user.click(screen.getByRole("button", { name: "Advanced" }));
    const summary = screen.getByRole("combobox", { name: "Reasoning summary" });
    expect(summary).toHaveTextContent(saved ? "Omitted" : "Auto");
    await user.click(summary);
    expect(screen.getAllByRole("option").map((option) => option.textContent)).toEqual(choices);
    await user.click(screen.getByRole("option", { name: next }));
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(updateModelProfile).toHaveBeenCalledWith(
        base.model_profiles[0].id,
        expect.objectContaining({ reasoning_summary: next.toLowerCase() }),
        "rev-1",
      ),
    );
  });

  it("clears the saved summary when switching back to Auto", async () => {
    const user = userEvent.setup();
    const base = makeConfigBootstrap();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue({
      ...base,
      model_profiles: [{ ...base.model_profiles[0], reasoning_summary: "none" }],
    });
    renderWithProviders(<SettingsPage />);
    await openSettingsTab(user, "Model profiles");
    await user.click(await screen.findByRole("button", { name: /^Edit / }));
    await user.click(screen.getByRole("button", { name: "Advanced" }));
    const summary = screen.getByRole("combobox", { name: "Reasoning summary" });
    expect(summary).toHaveTextContent("None");
    await selectRadixOption(user, summary, "Auto");
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(updateModelProfile).toHaveBeenCalledWith(
        base.model_profiles[0].id,
        expect.objectContaining({ reasoning_summary: null }),
        "rev-1",
      ),
    );
  });

  it("clears a saved sub-agent model when the provider changes", async () => {
    const user = userEvent.setup();
    const base = makeConfigBootstrap();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue({
      ...base,
      providers: [
        base.providers[0],
        { ...base.providers[0], id: "openai-other", name: "OpenAI Other" },
      ],
      model_profiles: [
        { ...base.model_profiles[0], id: "legacy", name: "Legacy", sub_agent_model: "legacy-sub-agent" },
      ],
    });
    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model profiles");
    await user.click(await screen.findByRole("button", { name: "Edit Legacy" }));
    await selectRadixOption(
      user,
      screen.getByRole("combobox", { name: "Provider" }),
      "OpenAI Other (OpenAI API)",
    );
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(updateModelProfile).toHaveBeenCalledWith(
        "legacy",
        expect.objectContaining({ provider_id: "openai-other", sub_agent_model: null }),
        "rev-1",
      ),
    );
  });

  it("preserves an existing reasoning mode when discovery is unavailable", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        model_profiles: [
          {
            ...makeConfigBootstrap().model_profiles[0],
            id: "pro",
            name: "Pro",
            model: "gpt-5.6-sol",
            reasoning_mode: "pro",
          },
        ],
      }),
    );
    vi.mocked(fetchProviderModels).mockResolvedValue({
      provider_id: "openai-main",
      provider_kind: "openai",
      discovery_supported: true,
      manual_entry_required: true,
      models: [],
      error: {
        code: "auth_required",
        message: "Missing authentication for provider 'openai'.",
        status_code: null,
      },
    });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model profiles");
    await screen.findByRole("button", { name: "Add profile" });
    await user.click(screen.getByRole("button", { name: /^Edit / }));
    await screen.findByText("Missing authentication for provider 'openai'.");
    await user.type(
      document.querySelector<HTMLInputElement>('input[name="profile-name"]')!,
      " Updated",
    );
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() =>
      expect(updateModelProfile).toHaveBeenCalledWith(
        "pro",
        expect.objectContaining({
          name: "Pro Updated",
          model: "gpt-5.6-sol",
          reasoning_mode: "pro",
        }),
        "rev-1",
      ),
    );
  });

  it("shows the stale-config banner when the active profile update conflicts", async () => {
    const user = userEvent.setup();
    vi.mocked(setActiveModelProfile).mockRejectedValue(
      new ApiError("Config has changed on disk.", 409),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model profiles");
    await screen.findByRole("button", { name: "Add profile" });
    await selectRadixOption(
      user,
      screen.getByRole("combobox", { name: /default profile/i }),
      "QA",
    );

    expect(
      await screen.findByText(
        "Settings were changed while you were editing. Please review and resubmit.",
      ),
    ).toBeInTheDocument();
  });

  it("renders a settings load error when bootstrap fails", async () => {
    vi.mocked(fetchConfigBootstrap).mockRejectedValue(new Error("boom"));

    renderWithProviders(<SettingsPage />);

    expect(await screen.findByText(/Failed to load settings:/)).toBeInTheDocument();
    expect(screen.getByText(/boom/)).toBeInTheDocument();
  });

  describe.each([
    {
      kind: "Skill",
      tab: "Skills",
      sourceUrl: "https://github.com/pbi-agent/skills",
      rowText: (id: string) => id,
      itemPath: (id: string) => `.agents/skills/${id}/SKILL.md`,
      installArgs: (id: string) => ({ skill_name: id }),
      install: installSkill,
      mock(options: InstallScenario) {
        let skills = options.existing.map((id) => ({
          id,
          name: id,
          description: `${id} description`,
          instructions: `# ${id}`,
          path: this.itemPath(id),
          enabled: true,
        }));
        vi.mocked(fetchConfigBootstrap).mockImplementation(() =>
          Promise.resolve(makeConfigBootstrap({ skills })),
        );
        vi.mocked(fetchSkillCandidates).mockResolvedValue({
          source: this.sourceUrl,
          ref: null,
          candidates: options.candidates.map((id) => ({
            name: id,
            description: `${id} description`,
            subpath: null,
            installed: options.existing.includes(id),
          })),
        });
        vi.mocked(installSkill).mockImplementation((request) => {
          const id = request.skill_name;
          if (id === options.failing) {
            return Promise.reject(new ApiError("Install failed", 500));
          }
          skills = [
            ...skills.filter((item) => item.id !== id),
            {
              id,
              name: id,
              description: `${id} description`,
              instructions: `# ${id}`,
              path: this.itemPath(id),
              enabled: true,
            },
          ];
          return Promise.resolve({
            installed: {
              name: id,
              install_path: `.agents/skills/${id}`,
              source: this.sourceUrl,
              ref: null,
              subpath: null,
            },
            skills,
            config_revision: "rev-2",
          });
        });
      },
    },
    {
      kind: "Command",
      tab: "Commands",
      sourceUrl: "https://github.com/pbi-agent/commands",
      rowText: (id: string) => `/${id}`,
      itemPath: (id: string) => `.agents/commands/${id}.md`,
      installArgs: (id: string) => ({ command_name: id }),
      install: installCommand,
      mock(options: InstallScenario) {
        const makeItem = (id: string) => ({
          id,
          name: id,
          slash_alias: `/${id}`,
          description: `${id} description`,
          instructions: `# ${id}`,
          path: this.itemPath(id),
          model_profile_id: null,
          allowed_tools: null,
          skills: null,
          sub_agents: null,
        });
        let commands = options.existing.map(makeItem);
        vi.mocked(fetchConfigBootstrap).mockImplementation(() =>
          Promise.resolve(makeConfigBootstrap({ commands })),
        );
        vi.mocked(fetchCommandCandidates).mockResolvedValue({
          source: this.sourceUrl,
          ref: null,
          candidates: options.candidates.map((id) => ({
            name: `${id} command`,
            command_id: id,
            slash_alias: `/${id}`,
            description: `${id} description`,
            model_profile_id: null,
            subpath: null,
            installed: options.existing.includes(id),
          })),
        });
        vi.mocked(installCommand).mockImplementation((request) => {
          const id = request.command_name;
          if (id === options.failing) {
            return Promise.reject(new ApiError("Install failed", 500));
          }
          commands = [...commands.filter((item) => item.id !== id), makeItem(id)];
          return Promise.resolve({
            installed: {
              command_id: id,
              slash_alias: `/${id}`,
              install_path: this.itemPath(id),
              source: this.sourceUrl,
              ref: null,
              subpath: null,
            },
            commands,
            config_revision: "rev-2",
          });
        });
      },
    },
    {
      kind: "Agent",
      tab: "Agents",
      sourceUrl: "https://github.com/pbi-agent/agents",
      rowText: (id: string) => id,
      itemPath: (id: string) => `.agents/agents/${id}.md`,
      installArgs: (id: string) => ({ agent_name: id }),
      install: installAgent,
      mock(options: InstallScenario) {
        const makeItem = (id: string) => ({
          id,
          name: id,
          description: `${id} description`,
          instructions: `${id} instructions`,
          path: this.itemPath(id),
          model_profile_id: null,
          allowed_tools: null,
          skills: null,
          commands: null,
          sub_agents: null,
          enabled: true,
        });
        let agents = options.existing.map(makeItem);
        vi.mocked(fetchConfigBootstrap).mockImplementation(() =>
          Promise.resolve(makeConfigBootstrap({ agents })),
        );
        vi.mocked(fetchAgentCandidates).mockResolvedValue({
          source: this.sourceUrl,
          ref: null,
          candidates: options.candidates.map((id) => ({
            agent_name: id,
            description: `${id} description`,
            model_profile_id: null,
            subpath: null,
            installed: options.existing.includes(id),
          })),
        });
        vi.mocked(installAgent).mockImplementation((request) => {
          const id = request.agent_name;
          if (id === options.failing) {
            return Promise.reject(new ApiError("Install failed", 500));
          }
          agents = [...agents.filter((item) => item.id !== id), makeItem(id)];
          return Promise.resolve({
            installed: {
              agent_name: id,
              install_path: this.itemPath(id),
              source: this.sourceUrl,
              ref: null,
              subpath: null,
            },
            agents,
            config_revision: "rev-2",
          });
        });
      },
    },
  ])("Add $kind dialog multi-install", (scenario) => {
    async function openAddDialog(user: ReturnType<typeof userEvent.setup>) {
      renderWithProviders(<SettingsPage />);
      await openSettingsTab(user, scenario.tab);
      await user.click(
        await screen.findByRole("button", { name: `Add ${scenario.kind.toLowerCase()}` }),
      );
      return screen.findByRole("dialog", {
        name: `Add Project ${scenario.kind}`,
      });
    }

    async function findRow(dialog: HTMLElement, id: string) {
      const label = await within(dialog).findByText(scenario.rowText(id));
      const row = label.closest<HTMLElement>("[data-candidate-row]");
      expect(row).not.toBeNull();
      return row as HTMLElement;
    }

    it("stays open after an install so another candidate can be installed", async () => {
      const user = userEvent.setup();
      scenario.mock({ existing: [], candidates: ["alpha", "beta"] });
      const dialog = await openAddDialog(user);

      const alphaRow = await findRow(dialog, "alpha");
      await user.click(within(alphaRow).getByRole("button", { name: "Install" }));

      expect(await within(alphaRow).findByText("Installed")).toBeInTheDocument();
      expect(within(alphaRow).getByRole("button", { name: "Replace" })).toBeEnabled();
      expect(dialog).toBeInTheDocument();
      expect(
        await screen.findByRole("button", { name: "Preview alpha", hidden: true }),
      ).toBeInTheDocument();

      const betaRow = await findRow(dialog, "beta");
      await user.click(within(betaRow).getByRole("button", { name: "Install" }));

      expect(await within(betaRow).findByText("Installed")).toBeInTheDocument();
      expect(scenario.install).toHaveBeenCalledTimes(2);
      expect(scenario.install).toHaveBeenLastCalledWith({
        source: scenario.sourceUrl,
        ...scenario.installArgs("beta"),
      });
      expect(
        await screen.findByRole("button", { name: "Preview beta", hidden: true }),
      ).toBeInTheDocument();
      expect(
        screen.getByRole("dialog", { name: `Add Project ${scenario.kind}` }),
      ).toBeInTheDocument();
    });

    it("marks candidates that already exist in the project as Installed", async () => {
      const user = userEvent.setup();
      scenario.mock({ existing: ["alpha"], candidates: ["alpha", "beta"] });
      const dialog = await openAddDialog(user);

      const alphaRow = await findRow(dialog, "alpha");
      expect(within(alphaRow).getByText("Installed")).toBeInTheDocument();
      expect(within(alphaRow).queryByRole("button", { name: "Install" })).toBeNull();
      expect(within(alphaRow).getByRole("button", { name: "Replace" })).toBeEnabled();

      const betaRow = await findRow(dialog, "beta");
      expect(within(betaRow).getByRole("button", { name: "Install" })).toBeEnabled();
    });

    it("reinstalls an Installed candidate after confirming Replace and stays open", async () => {
      const user = userEvent.setup();
      scenario.mock({ existing: ["alpha"], candidates: ["alpha"] });
      const dialog = await openAddDialog(user);

      const alphaRow = await findRow(dialog, "alpha");
      await user.click(within(alphaRow).getByRole("button", { name: "Replace" }));
      const confirm = await screen.findByRole("group", {
        name: new RegExp(`^Replace ${scenario.kind.toLowerCase()} "alpha`),
      });
      expect(screen.queryByRole("alertdialog")).toBeNull();
      expect(confirm).toHaveTextContent("Local changes will be lost");
      expect(scenario.install).not.toHaveBeenCalled();
      await user.click(within(confirm).getByRole("button", { name: "Replace" }));

      await waitFor(() =>
        expect(scenario.install).toHaveBeenCalledWith({
          source: scenario.sourceUrl,
          ...scenario.installArgs("alpha"),
          force: true,
        }),
      );
      expect(
        await within(alphaRow).findByRole("button", { name: "Replace" }),
      ).toBeEnabled();
      expect(within(alphaRow).getByText("Installed")).toBeInTheDocument();
      expect(
        screen.getByRole("dialog", { name: `Add Project ${scenario.kind}` }),
      ).toBeInTheDocument();
    });

    it("does not reinstall when the Replace confirmation is cancelled", async () => {
      const user = userEvent.setup();
      scenario.mock({ existing: ["alpha"], candidates: ["alpha"] });
      const dialog = await openAddDialog(user);

      const alphaRow = await findRow(dialog, "alpha");
      await user.click(within(alphaRow).getByRole("button", { name: "Replace" }));
      const confirm = await within(alphaRow).findByRole("group", { name: /^Replace/ });
      await user.click(within(confirm).getByRole("button", { name: "Cancel" }));

      await waitFor(() =>
        expect(confirm).not.toBeInTheDocument(),
      );
      expect(scenario.install).not.toHaveBeenCalled();
      expect(within(alphaRow).getByText("Installed")).toBeInTheDocument();
    });

    it("shows a failed install in the open dialog without marking the row Installed", async () => {
      const user = userEvent.setup();
      scenario.mock({ existing: [], candidates: ["alpha"], failing: "alpha" });
      const dialog = await openAddDialog(user);

      const alphaRow = await findRow(dialog, "alpha");
      await user.click(within(alphaRow).getByRole("button", { name: "Install" }));

      expect(await within(dialog).findByText("Install failed")).toBeInTheDocument();
      expect(
        screen.getByRole("dialog", { name: `Add Project ${scenario.kind}` }),
      ).toBeInTheDocument();
      expect(within(alphaRow).getByRole("button", { name: "Install" })).toBeEnabled();
      expect(within(alphaRow).queryByText("Installed")).toBeNull();
    });
  });
});
