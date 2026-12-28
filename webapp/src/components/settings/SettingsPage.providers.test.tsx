import {
  setupSettingsPage,
  openSettingsTab,
  openProviderActionMenu,
  openSelectListbox,
  selectRadixOption,
  openProviderKindMenu,
  selectProviderKind,
} from "./SettingsPage.setup";
import userEvent from "@testing-library/user-event";
import { screen, waitFor, within } from "@testing-library/react";
import { SettingsPage } from "./SettingsPage";
import { renderWithProviders } from "../../test/render";
import {
  createProvider,
  fetchConfigBootstrap,
  fetchLocalSttStatus,
  fetchProviderAuthFlow,
  fetchProviderUsageLimits,
  logoutProviderAuth,
  refreshProviderAuth,
  setActiveModelProfile,
  setCommitMessages,
  setNewSessions,
  setTitleGeneration,
  fetchTitleModelStatus,
  downloadTitleModel,
  setNextPromptSuggestions,
  setPromptEnhancementProfile,
  setSttProvider,
  startLocalSttDownload,
  startProviderAuthFlow,
  updateMaintenanceConfig,
} from "../../api";
import type { ConfigBootstrapPayload } from "../../types";

import {
  makeConfigBootstrap,
  makeApiKeyProvider,
  makeXaiAccountProvider,
  withXaiMetadata,
} from "./SettingsPage.fixtures";
describe("SettingsPage", () => {
  setupSettingsPage();

  it("saves maintenance retention days", async () => {
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Data retention");

    const input = await screen.findByLabelText("Retention days");
    expect(input).toHaveValue(30);
    await user.clear(input);
    await user.type(input, "14");
    const saveButton = screen.getByRole("button", { name: "Save" });
    expect(saveButton).toHaveAttribute("data-settings-action-button");
    expect(saveButton).toHaveAttribute("data-variant", "ghost");
    expect(saveButton).toHaveAttribute("data-size", "sm");
    await user.click(saveButton);

    await waitFor(() => {
      expect(updateMaintenanceConfig).toHaveBeenCalledWith(14, "rev-1");
    });
  });

  it("rejects fractional maintenance retention days", async () => {
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Data retention");

    const input = await screen.findByLabelText("Retention days");
    await user.clear(input);
    await user.type(input, "1.5");
    await user.click(screen.getByRole("button", { name: "Save" }));

    expect(await screen.findByText("Retention days must be a whole number of at least 1.")).toBeInTheDocument();
    expect(updateMaintenanceConfig).not.toHaveBeenCalled();
  });

  it("renders the onboarding and empty-provider states when config is blank", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        providers: [],
        model_profiles: [],
        active_profile_id: null,
      }),
    );

    renderWithProviders(<SettingsPage />);

    expect(await screen.findByText(/Add a provider, sign in if prompted/)).toBeInTheDocument();
    await openSettingsTab(user, "Providers");
    expect(screen.getByText("No providers configured")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Add provider" })).toHaveLength(1);
    await openSettingsTab(user, "Model profiles");
    expect(screen.getByRole("button", { name: "Add profile" })).toBeDisabled();
  });

  it("updates the default profile through the API", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model profiles");
    await screen.findByRole("button", { name: "Add profile" });
    await selectRadixOption(
      user,
      screen.getByRole("combobox", { name: /default profile/i }),
      "QA",
    );

    await waitFor(() =>
      expect(setActiveModelProfile).toHaveBeenCalledWith("qa", "rev-1"),
    );
  });

  it("saves the selected speech-to-text provider automatically", async () => {
    const user = userEvent.setup();
    const googleProvider = makeApiKeyProvider(
      "google-main",
      "Google Main",
      "google",
    );
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        providers: [...makeConfigBootstrap().providers, googleProvider],
        stt_provider_id: null,
      }),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Speech-to-text");
    const providerSelect = await screen.findByRole("combobox", {
      name: /speech-to-text provider/i,
    });
    const providerControl = providerSelect.closest("[data-settings-active-control]");
    expect(providerControl).not.toBeNull();
    expect(
      within(providerControl as HTMLElement).getByText("Default"),
    ).toBeInTheDocument();
    expect(providerSelect).toHaveAttribute("data-settings-active-select");

    await selectRadixOption(user, providerSelect, "Google Main (Google)");

    expect(
      screen.queryByRole("button", { name: "Save Speech Provider" }),
    ).not.toBeInTheDocument();

    await waitFor(() =>
      expect(setSttProvider).toHaveBeenCalledWith("google-main", "rev-1"),
    );
  });

  it("selects a prompt enhancement model profile automatically", async () => {
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model assignments");
    const profileSelect = await screen.findByRole("combobox", {
      name: /prompt enhancement model profile/i,
    });
    const profileControl = profileSelect.closest("[data-settings-active-control]");
    expect(profileControl).not.toBeNull();
    expect(
      within(profileControl as HTMLElement).getByText("Current model"),
    ).toBeInTheDocument();

    await selectRadixOption(user, profileSelect, "Analysis (OpenAI Main)");

    await waitFor(() =>
      expect(setPromptEnhancementProfile).toHaveBeenCalledWith(
        "analysis",
        "rev-1",
      ),
    );
  });

  it("chooses who writes commit messages, or that nobody does", async () => {
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage />);
    await openSettingsTab(user, "Model assignments");
    const select = await screen.findByRole("combobox", { name: "Commit messages model profile" });
    expect(select).toHaveTextContent("Current model");
    await selectRadixOption(user, select, "Analysis (OpenAI Main)");
    await waitFor(() => expect(setCommitMessages).toHaveBeenCalledWith(true, "analysis", "rev-1"));
    await selectRadixOption(user, select, "Do not write messages");
    await waitFor(() => expect(setCommitMessages).toHaveBeenLastCalledWith(false, null, "rev-1"));
  });

  it("chooses where new sessions work", async () => {
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage />);
    await openSettingsTab(user, "Preferences");
    expect(await screen.findByRole("radio", { name: "Project folder" })).toBeChecked();
    await user.click(screen.getByRole("radio", { name: "Git worktree" }));
    await waitFor(() => expect(setNewSessions).toHaveBeenCalledWith(true, "rev-1"));
    vi.mocked(setNewSessions).mockRejectedValueOnce(new Error("Disk is full."));
    await user.click(screen.getByRole("radio", { name: "Git worktree" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Disk is full.");
  });

  it("downloads the local title model only after confirmation", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(makeConfigBootstrap({ generate_titles: true, title_mode: "local" }));
    const status = { total_bytes: 1100000000, downloaded_bytes: 0, error: null };
    vi.mocked(fetchTitleModelStatus).mockResolvedValue({ ...status, state: "missing" });
    vi.mocked(downloadTitleModel).mockResolvedValue({ ...status, state: "downloading" });
    renderWithProviders(<SettingsPage />);
    await openSettingsTab(user, "Model assignments");
    const button = await screen.findByRole("button", { name: /Download model/ });
    await user.click(button);
    expect(screen.getByRole("alertdialog")).toHaveTextContent("1100 MB");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(downloadTitleModel).not.toHaveBeenCalled();
    await user.click(button);
    await user.click(screen.getByRole("button", { name: "Download" }));
    expect(await screen.findByRole("progressbar")).toBeInTheDocument();
    expect(downloadTitleModel).toHaveBeenCalledTimes(1);
  });

  it("offers the on-device download when title generation is first enabled", async () => {
    vi.mocked(fetchTitleModelStatus).mockResolvedValue({ state: "missing", downloaded_bytes: 0, total_bytes: 1100000000, error: null });
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage />);
    await openSettingsTab(user, "Model assignments");
    const toggle = await screen.findByRole("switch", { name: "Title generation" });
    expect(toggle).not.toBeChecked();
    expect(screen.queryByRole("combobox", { name: "Title generation model profile" })).toBeNull();
    expect(fetchTitleModelStatus).not.toHaveBeenCalled();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(makeConfigBootstrap({ generate_titles: true }));
    await user.click(toggle);
    expect(await screen.findByRole("button", { name: /Download model/ })).toBeEnabled();
    expect(setTitleGeneration).toHaveBeenCalledWith({ generate_titles: true, title_mode: "local", title_profile_id: null }, "rev-1");
    expect(downloadTitleModel).not.toHaveBeenCalled();
  });

  it("keeps the selected title profile when switched off", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(makeConfigBootstrap({ generate_titles: true, title_mode: "model", title_profile_id: "analysis" }));
    renderWithProviders(<SettingsPage />);
    await openSettingsTab(user, "Model assignments");
    await user.click(await screen.findByRole("switch", { name: "Title generation" }));
    await waitFor(() => expect(setTitleGeneration).toHaveBeenCalledWith({ generate_titles: false, title_mode: "model", title_profile_id: "analysis" }, "rev-1"));
  });

  it("chooses a title profile without downloading a model", async () => {
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(makeConfigBootstrap({ generate_titles: true, title_mode: "local" }));
    const user = userEvent.setup();
    vi.mocked(fetchTitleModelStatus).mockResolvedValue({ state: "ready", downloaded_bytes: 1, total_bytes: 1, error: null });
    renderWithProviders(<SettingsPage />);
    await openSettingsTab(user, "Model assignments");
    const model = await screen.findByRole("combobox", { name: "Title generation model profile" });
    expect(model).toHaveTextContent("On-device model");
    expect(await screen.findByRole("alert")).toHaveTextContent("Installed. Generates titles locally.");
    await selectRadixOption(user, model, "Analysis (OpenAI Main)");
    await waitFor(() => expect(setTitleGeneration).toHaveBeenCalledWith({ generate_titles: true, title_mode: "model", title_profile_id: "analysis" }, "rev-1"));
    expect(downloadTitleModel).not.toHaveBeenCalled();
  });

  it("sets up suggestions for the next message", async () => {
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage />);
    await openSettingsTab(user, "Model assignments");
    const toggle = await screen.findByRole("switch", { name: "Prompt suggestions" });
    const model = screen.getByRole("combobox", { name: "Prompt suggestions model profile" });
    expect(toggle).toBeChecked();
    expect(model).toHaveTextContent("Current model");
    await selectRadixOption(user, model, "Analysis (OpenAI Main)");
    await waitFor(() => expect(setNextPromptSuggestions).toHaveBeenCalledWith(true, "analysis", "rev-1"));
    vi.mocked(setNextPromptSuggestions).mockRejectedValueOnce(new Error("Disk is full."));
    await user.click(toggle);
    expect(await screen.findByRole("alert")).toHaveTextContent("Disk is full.");
    expect(toggle).toBeChecked();
  });

  it("keeps the model of suggestions while they are off", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({ suggest_next_prompt: false, next_prompt_profile_id: "analysis" }),
    );
    renderWithProviders(<SettingsPage />);
    await openSettingsTab(user, "Model assignments");
    expect(screen.queryByRole("combobox", { name: "Prompt suggestions model profile" })).toBeNull();
    await user.click(screen.getByRole("switch", { name: "Prompt suggestions" }));
    await waitFor(() => expect(setNextPromptSuggestions).toHaveBeenCalledWith(true, "analysis", "rev-1"));
  });

  it("clears the prompt enhancement profile back to the current model", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({ prompt_enhancement_profile_id: "analysis" }),
    );
    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model assignments");
    const profileSelect = await screen.findByRole("combobox", {
      name: /prompt enhancement model profile/i,
    });
    await selectRadixOption(user, profileSelect, "Current model");

    await waitFor(() =>
      expect(setPromptEnhancementProfile).toHaveBeenCalledWith(null, "rev-1"),
    );
  });

  it("selects the on-device speech model and shows its download", async () => {
    const user = userEvent.setup();
    const missing = {
      state: "missing" as const,
      downloaded_bytes: 0,
      total_bytes: 515_000_000,
      error: null,
    };
    vi.mocked(fetchLocalSttStatus).mockResolvedValue(missing);
    vi.mocked(setSttProvider).mockImplementation(() => {
      vi.mocked(fetchConfigBootstrap).mockResolvedValue(
        makeConfigBootstrap({ stt_provider_id: "@local" }),
      );
      vi.mocked(fetchLocalSttStatus).mockResolvedValue({
        ...missing,
        state: "downloading",
        downloaded_bytes: 103_000_000,
      });
      return Promise.resolve({
        stt_provider_id: "@local",
        config_revision: "rev-2",
      });
    });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Speech-to-text");
    const providerSelect = await screen.findByRole("combobox", {
      name: /speech-to-text provider/i,
    });
    await selectRadixOption(user, providerSelect, "On this device (Parakeet v3)");

    await waitFor(() =>
      expect(setSttProvider).toHaveBeenCalledWith("@local", "rev-1"),
    );
    expect(
      await screen.findByText(/Downloading the speech model: 20% of 515 MB/),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("progressbar", { name: "Speech model download" }),
    ).toBeInTheDocument();
  });

  it("retries a failed on-device speech model download", async () => {
    const user = userEvent.setup();
    const failed = {
      state: "failed" as const,
      downloaded_bytes: 28_000_000,
      total_bytes: 515_000_000,
      error: "checksum mismatch",
    };
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({ stt_provider_id: "@local" }),
    );
    vi.mocked(fetchLocalSttStatus).mockResolvedValue(failed);
    vi.mocked(startLocalSttDownload).mockImplementation(() => {
      const ready = { ...failed, state: "ready" as const, error: null };
      vi.mocked(fetchLocalSttStatus).mockResolvedValue(ready);
      return Promise.resolve(ready);
    });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Speech-to-text");
    expect(
      await screen.findByText(
        "The speech model download failed: checksum mismatch.",
      ),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Retry download" }));

    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent(
      "Installed. Transcribes locally. Audio never reaches a provider.",
    ));
    expect(startLocalSttDownload).toHaveBeenCalledTimes(1);
  });

  it("shows speech provider empty state when no STT provider has credentials", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        providers: [
          {
            ...makeConfigBootstrap().providers[0],
            has_secret: false,
          },
        ],
      }),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Speech-to-text");

    expect(
      await screen.findByText("No speech-to-text provider ready"),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "Add OpenAI, xAI, Google, Deepgram, or ElevenLabs provider credentials first.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/OpenAI Main \(OpenAI API\)/),
    ).toBeInTheDocument();
  });

  it("does not offer connected X account providers for speech-to-text", async () => {
    const user = userEvent.setup();
    const bootstrap = makeConfigBootstrap({
      providers: [
        {
          ...makeConfigBootstrap().providers[0],
          has_secret: false,
        },
        makeXaiAccountProvider(),
      ],
    });
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(withXaiMetadata(bootstrap));

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Speech-to-text");

    expect(
      await screen.findByText("No speech-to-text provider ready"),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("combobox", { name: /speech-to-text provider/i }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText(/X Account \(xAI\)/)).not.toBeInTheDocument();
  });

  it("renders provider capability badges in the provider list", async () => {
    const user = userEvent.setup();
    const elevenLabsProvider = makeApiKeyProvider(
      "elevenlabs-main",
      "ElevenLabs Main",
      "elevenlabs",
    );
    const xaiAccountProvider = makeXaiAccountProvider();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      withXaiMetadata(
        makeConfigBootstrap({
          providers: [
            ...makeConfigBootstrap().providers,
            elevenLabsProvider,
            xaiAccountProvider,
          ],
        }),
      ),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    const openAiCard = (await screen.findByText("OpenAI Main")).closest(
      "[data-settings-provider-card]",
    );
    const chatGptCard = (await screen.findByText("ChatGPT Main")).closest(
      "[data-settings-provider-card]",
    );
    const elevenLabsCard = (await screen.findByText("ElevenLabs Main")).closest(
      "[data-settings-provider-card]",
    );
    const xaiAccountCard = (await screen.findByText("X Account")).closest(
      "[data-settings-provider-card]",
    );

    expect(openAiCard).not.toBeNull();
    expect(chatGptCard).not.toBeNull();
    expect(elevenLabsCard).not.toBeNull();
    expect(xaiAccountCard).not.toBeNull();

    expect(openAiCard).toHaveTextContent("Speech-to-text");
    expect(openAiCard).not.toHaveTextContent("Speech-to-text only");
    expect(chatGptCard).not.toHaveTextContent("Speech-to-text");
    expect(elevenLabsCard).toHaveTextContent("Speech-to-text only");
    expect(xaiAccountCard).not.toHaveTextContent("Speech-to-text");
    expect(openAiCard?.querySelector('[data-slot="badge"]')).toBeNull();
    await user.click(screen.getByRole("button", { name: "Edit OpenAI Main" }));
    expect(await screen.findAllByRole("dialog")).toHaveLength(1);
  });

  it("marks STT-only provider kinds in the Add Provider dropdown", async () => {
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    await user.click(await screen.findByRole("button", { name: "Add provider" }));

    const dialog = await screen.findByRole("dialog", { name: "Add provider" });
    await user.click(within(dialog).getByRole("combobox", { name: "Kind" }));

    const listbox = await screen.findByRole("listbox");
    const openAiOption = within(listbox)
      .getByText("OpenAI API")
      .closest('[role="option"]');
    const googleOption = within(listbox)
      .getByText("Google")
      .closest('[role="option"]');
    const deepgramOption = within(listbox)
      .getByText("Deepgram")
      .closest('[role="option"]');
    const elevenLabsOption = within(listbox)
      .getByText("ElevenLabs")
      .closest('[role="option"]');

    expect(openAiOption).not.toBeNull();
    expect(googleOption).not.toBeNull();
    expect(deepgramOption).not.toBeNull();
    expect(elevenLabsOption).not.toBeNull();

    expect(
      within(openAiOption as HTMLElement).queryByText("STT"),
    ).not.toBeInTheDocument();
    expect(
      within(googleOption as HTMLElement).queryByText("STT"),
    ).not.toBeInTheDocument();
    expect(
      within(deepgramOption as HTMLElement).getByText("STT"),
    ).toHaveAttribute("data-slot", "badge-label");
    expect(
      within(elevenLabsOption as HTMLElement).getByText("STT"),
    ).toHaveAttribute("data-slot", "badge-label");
  });

  it("disables adding model profiles when only STT-only providers exist", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        providers: [
          makeApiKeyProvider("deepgram-main", "Deepgram Main", "deepgram"),
        ],
        model_profiles: [],
        active_profile_id: null,
      }),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model profiles");

    expect(await screen.findByRole("button", { name: "Add profile" })).toBeDisabled();
    expect(screen.getAllByText(/Add an LLM provider/i).length).toBeGreaterThan(0);
  });

  it("excludes STT-only providers from the model profile provider picker", async () => {
    const user = userEvent.setup();
    const deepgramProvider = makeApiKeyProvider(
      "deepgram-main",
      "Deepgram Main",
      "deepgram",
    );
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        providers: [makeConfigBootstrap().providers[0], deepgramProvider],
      }),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model profiles");
    await user.click(await screen.findByRole("button", { name: "Add profile" }));

    const dialog = await screen.findByRole("dialog", { name: "Add profile" });
    const providerSelect = within(dialog).getByRole("combobox", {
      name: "Provider",
    });
    const listbox = await openSelectListbox(user, providerSelect);
    expect(
      within(listbox).getByRole("option", {
        name: "OpenAI Main (OpenAI API)",
      }),
    ).toBeInTheDocument();
    expect(
      within(listbox).queryByRole("option", {
        name: "Deepgram Main (Deepgram)",
      }),
    ).not.toBeInTheDocument();
  });

  it("renders tool visibility as plain metadata", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model profiles");

    const badges = await screen.findAllByText("Tools: shell, read_media, sub_agent");
    const badge = badges[0].closest('[data-slot="badge"]');
    expect(badge).toBeNull();
  });

  it("labels raw tools on profile cards", async () => {
    const user = userEvent.setup();
    const base = makeConfigBootstrap();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue({
      ...base,
      model_profiles: base.model_profiles.map((profile) => ({
        ...profile,
        allowed_tools: ["read_media", "shell"],
      })),
    });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Model profiles");

    expect((await screen.findAllByText("Tools: read_media, shell")).length).toBeGreaterThan(0);
  });

  it("opens the usage-limits dialog only for connected subscription providers", async () => {
    const user = userEvent.setup();
    const base = makeConfigBootstrap();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        providers: [
          base.providers[0],
          {
            ...base.providers[1],
            auth_status: {
              ...base.providers[1].auth_status,
              session_status: "connected",
              has_session: true,
              email: "user@example.com",
              plan_type: "Plus",
            },
          },
        ],
      }),
    );
    vi.mocked(fetchProviderUsageLimits).mockResolvedValue({
      provider_id: "chatgpt-main",
      provider_kind: "chatgpt",
      account_label: "user@example.com",
      plan_type: "Plus",
      fetched_at: "2026-05-01T00:00:00Z",
      buckets: [
        {
          id: "codex",
          label: "Codex",
          unlimited: false,
          overage_allowed: false,
          overage_count: 0,
          status: "warning",
          credits: { has_credits: true, unlimited: false, balance: "9.99" },
          windows: [
            {
              name: "5h",
              used_percent: 80,
              remaining_percent: 20,
              window_minutes: 300,
              resets_at: 1_800_000_000,
              reset_at_iso: null,
              used_requests: null,
              total_requests: null,
              remaining_requests: null,
            },
            {
              name: "weekly",
              used_percent: 35,
              remaining_percent: 65,
              window_minutes: 10_080,
              resets_at: 1_800_500_000,
              reset_at_iso: null,
              used_requests: null,
              total_requests: null,
              remaining_requests: null,
            },
          ],
        },
      ],
    });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    expect(await screen.findByText("ChatGPT Main")).toBeInTheDocument();

    // Usage data must NOT be fetched eagerly on render.
    expect(fetchProviderUsageLimits).not.toHaveBeenCalled();

    // API-key providers should not expose a Usage action.
    await openProviderActionMenu(user, "OpenAI Main");
    expect(
      screen.queryByRole("menuitem", { name: "Usage" }),
    ).not.toBeInTheDocument();
    await user.keyboard("{Escape}");

    await openProviderActionMenu(user, "ChatGPT Main");
    await user.click(screen.getByRole("menuitem", { name: "Usage" }));

    expect(
      await screen.findByRole("dialog", { name: /Usage & limits/i }),
    ).toBeInTheDocument();

    expect(fetchProviderUsageLimits).toHaveBeenCalledWith("chatgpt-main");
    expect(fetchProviderUsageLimits).not.toHaveBeenCalledWith("openai-main");

    expect(await screen.findByText("Codex")).toBeInTheDocument();
    expect(screen.getByText("5h limit")).toBeInTheDocument();
    expect(screen.getByText("weekly limit")).toBeInTheDocument();
    expect(screen.getByText("80% used")).toBeInTheDocument();
    expect(screen.getByText("35% used")).toBeInTheDocument();
    expect(screen.getByText("Credits: 9.99")).toBeInTheDocument();
  });

  it("shows provider auth controls and starts the browser auth flow", async () => {
    const user = userEvent.setup();
    const { queryClient } = renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    expect(await screen.findByText("ChatGPT Main")).toBeInTheDocument();
    await openProviderActionMenu(user, "ChatGPT Main");
    await user.click(screen.getByRole("menuitem", { name: "Connect" }));

    expect(await screen.findByText("Connect ChatGPT account")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Start browser sign-in" }));

    expect(startProviderAuthFlow).toHaveBeenCalledWith("chatgpt-main", "browser");
    expect(window.open).toHaveBeenCalledWith(
      "https://chatgpt.com/auth",
      "_blank",
      "noopener,noreferrer",
    );

    await user.click(screen.getByRole("button", { name: "Check status" }));

    await waitFor(() =>
      expect(fetchProviderAuthFlow).toHaveBeenCalledWith(
        "chatgpt-main",
        "flow-1",
      ),
    );
    await waitFor(() =>
      expect(queryClient.isFetching({ queryKey: ["config-bootstrap"] })).toBe(0),
    );
    expect(await screen.findByText(/Connected as user@example.com/)).toBeInTheDocument();
  });

  it("uses provider metadata to render a device-only Copilot auth flow", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        providers: [
          {
            id: "copilot-main",
            name: "Copilot Main",
            kind: "github_copilot",
            auth_mode: "copilot_account",
            responses_url: "https://api.githubcopilot.com/responses",
            generic_api_url: null,
            google_cloud_project: null,
            google_cloud_location: null,
            secret_source: "none",
            secret_env_var: null,
            has_secret: false,
            supports_stt: false,
            auth_status: {
              auth_mode: "copilot_account",
              backend: "github_copilot",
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
      }),
    );
    vi.mocked(startProviderAuthFlow).mockResolvedValue({
      provider: makeConfigBootstrap({
        providers: [
          {
            id: "copilot-main",
            name: "Copilot Main",
            kind: "github_copilot",
            auth_mode: "copilot_account",
            responses_url: "https://api.githubcopilot.com/responses",
            generic_api_url: null,
            google_cloud_project: null,
            google_cloud_location: null,
            secret_source: "none",
            secret_env_var: null,
            has_secret: false,
            supports_stt: false,
            auth_status: {
              auth_mode: "copilot_account",
              backend: "github_copilot",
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
      }).providers[0],
      auth_status: {
        auth_mode: "copilot_account",
        backend: "github_copilot",
        session_status: "missing",
        has_session: false,
        can_refresh: false,
        account_id: null,
        email: null,
        plan_type: null,
        expires_at: null,
      },
      flow: {
        flow_id: "copilot-flow-1",
        provider_id: "copilot-main",
        backend: "github_copilot",
        method: "device",
        status: "pending",
        authorization_url: null,
        callback_url: null,
        verification_url: "https://github.com/login/device",
        user_code: "ABCD-EFGH",
        interval_seconds: 5,
        error_message: null,
        created_at: "2026-04-18T00:00:00Z",
        updated_at: "2026-04-18T00:00:00Z",
      },
      session: null,
    });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    expect(await screen.findByText("Copilot Main")).toBeInTheDocument();
    await openProviderActionMenu(user, "Copilot Main");
    await user.click(screen.getByRole("menuitem", { name: "Connect" }));

    expect(
      await screen.findByText("Connect GitHub Copilot account"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Authorize Copilot Main with your GitHub Copilot subscription account."),
    ).toBeInTheDocument();
    expect(screen.queryByText("Method")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Generate device code" }));
    expect(startProviderAuthFlow).toHaveBeenCalledWith("copilot-main", "device");
  });

  it("uses the standard task form shell for the provider form", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    await user.click(await screen.findByRole("button", { name: "Add provider" }));

    const dialog = screen.getByRole("dialog", { name: "Add provider" });
    expect(dialog.querySelector('[data-slot="dialog-title"]')).toHaveTextContent("Add provider");
    expect(dialog.querySelector("[data-form-dialog-body]")).not.toBeNull();
    expect(document.querySelector('input[name="provider-name"]')).toHaveAttribute(
      "data-settings-input",
    );
    expect(within(dialog).getByRole("combobox", { name: "Kind" })).toHaveAttribute(
      "data-settings-select",
    );
    const credentialSource = document.querySelector("[data-settings-secret-mode-tabs]");
    expect(credentialSource).not.toBeNull();
    const [envVarSourceButton, apiKeySourceButton] = Array.from(
      credentialSource?.querySelectorAll('[data-slot="toggle-group-item"]') ?? [],
    );
    expect(envVarSourceButton).toHaveTextContent("Env var");
    expect(envVarSourceButton).toHaveAttribute("data-state", "on");
    await user.click(apiKeySourceButton as HTMLElement);
    expect(apiKeySourceButton).toHaveTextContent("API key");
    expect(apiKeySourceButton).toHaveAttribute("data-state", "on");
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveAttribute(
      "data-variant",
      "outline",
    );
    expect(screen.getByRole("button", { name: "Add provider" })).toHaveAttribute(
      "data-variant",
      "default",
    );
  });

  it("uses provider kind labels and descriptions in the provider form", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    await user.click(await screen.findByRole("button", { name: "Add provider" }));

    const menu = await openProviderKindMenu(user);
    expect(within(menu).getByText("OpenAI API")).toBeInTheDocument();
    expect(
      within(menu).getByText("ChatGPT Subscription"),
    ).toBeInTheDocument();
    expect(
      within(menu).getByText("GitHub Copilot Subscription"),
    ).toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(screen.queryByText("Uses an OpenAI API key.")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "About Kind" }));
    expect(await screen.findByRole("tooltip")).toHaveTextContent("Uses an OpenAI API key.");
  });

  it("configures Azure provider fields and saves the Azure URL", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        options: {
          ...makeConfigBootstrap().options,
          provider_kinds: ["openai", "azure", "chatgpt"],
        },
      }),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    await user.click(await screen.findByRole("button", { name: "Add provider" }));
    await selectProviderKind(user, "Azure");

    expect(
      within(screen.getByRole("dialog", { name: "Add provider" })).getByRole(
        "combobox",
        { name: "Kind" },
      ),
    ).toHaveTextContent("Azure");
    expect(screen.getByDisplayValue("AZURE_API_KEY")).toBeInTheDocument();
    expect(screen.getByText("Azure endpoint URL")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "About Azure endpoint URL" })).toBeInTheDocument();

    await user.type(screen.getByPlaceholderText("e.g. My OpenAI"), "Azure Main");
    await user.type(
      screen.getByPlaceholderText(
        "https://<resource>.openai.azure.com/openai/v1/responses",
      ),
      "https://example-resource.openai.azure.com/openai/v1/responses",
    );
    await user.click(screen.getByRole("button", { name: "Add provider" }));

    await waitFor(() =>
      expect(createProvider).toHaveBeenCalledWith(
        {
          name: "Azure Main",
          kind: "azure",
          auth_mode: "api_key",
          api_key: null,
          api_key_env: "AZURE_API_KEY",
          responses_url:
            "https://example-resource.openai.azure.com/openai/v1/responses",
          generic_api_url: null,
          google_cloud_project: null,
          google_cloud_location: null,
        },
        "rev-1",
      ),
    );
  });

  it("configures Google GCP provider project and location fields", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        options: {
          ...makeConfigBootstrap().options,
          provider_kinds: ["openai", "google_gcp"],
          provider_metadata: {
            ...makeConfigBootstrap().options.provider_metadata,
            google_gcp: {
              label: "Google Cloud Vertex AI",
              description:
                "Uses Google Cloud Vertex AI with an API key, explicit bearer token, or Application Default Credentials.",
              default_auth_mode: "api_key",
              auth_modes: ["api_key"],
              auth_mode_metadata: {
                api_key: {
                  label: "API key",
                  account_label: null,
                  supported_methods: [],
                },
              },
              default_model: "gemini-2.5-flash",
              default_sub_agent_model: "gemini-2.5-flash",
              default_responses_url: "",
              default_generic_api_url: null,
              supports_responses_url: true,
              supports_generic_api_url: false,
              supports_service_tier: false,
              supports_image_inputs: true,
              supports_model_profiles: true,
              supports_stt: false,
            },
          },
        },
      }),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    await user.click(await screen.findByRole("button", { name: "Add provider" }));
    await selectProviderKind(user, "Google Cloud Vertex AI");

    expect(screen.getByDisplayValue("GOOGLE_API_KEY")).toBeInTheDocument();
    expect(screen.getByText("Google Cloud project")).toBeInTheDocument();
    expect(screen.getByText("Google Cloud location")).toBeInTheDocument();

    await user.type(screen.getByPlaceholderText("e.g. My OpenAI"), "GCP Main");
    await user.type(screen.getByPlaceholderText("my-gcp-project"), "saved-project");
    await user.type(screen.getByPlaceholderText("global"), "us-east5");
    await user.click(screen.getByRole("button", { name: "Add provider" }));

    await waitFor(() =>
      expect(createProvider).toHaveBeenCalledWith(
        {
          name: "GCP Main",
          kind: "google_gcp",
          auth_mode: "api_key",
          api_key: null,
          api_key_env: "GOOGLE_API_KEY",
          responses_url: null,
          generic_api_url: null,
          google_cloud_project: "saved-project",
          google_cloud_location: "us-east5",
        },
        "rev-1",
      ),
    );
  });

  it("opens provider auth immediately after creating a subscription-backed provider", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    await user.click(await screen.findByRole("button", { name: "Add provider" }));
    await selectProviderKind(user, "ChatGPT Subscription");
    await user.type(screen.getByPlaceholderText("e.g. My OpenAI"), "ChatGPT Starter");

    expect(
      screen.getByText(
        "Save this provider to continue directly into sign-in for your ChatGPT subscription account.",
      ),
    ).toBeInTheDocument();

    vi.mocked(createProvider).mockResolvedValueOnce({
      provider: {
        id: "chatgpt-starter",
        name: "ChatGPT Starter",
        kind: "chatgpt",
        auth_mode: "chatgpt_account",
        responses_url: null,
        generic_api_url: null,
        google_cloud_project: null,
        google_cloud_location: null,
        secret_source: "none",
        secret_env_var: null,
        has_secret: false,
        supports_stt: false,
        auth_status: {
          auth_mode: "chatgpt_account",
          backend: "openai-chatgpt",
          session_status: "missing",
          has_session: false,
          can_refresh: false,
          account_id: null,
          email: null,
          plan_type: null,
          expires_at: null,
        },
      },
      config_revision: "rev-2",
    });

    await user.click(screen.getByRole("button", { name: "Add provider" }));

    await waitFor(() =>
      expect(createProvider).toHaveBeenCalledWith(
        {
          name: "ChatGPT Starter",
          kind: "chatgpt",
          auth_mode: "chatgpt_account",
          api_key: null,
          api_key_env: null,
          responses_url: null,
          generic_api_url: null,
          google_cloud_project: null,
          google_cloud_location: null,
        },
        "rev-1",
      ),
    );
    expect(await screen.findByText("Connect ChatGPT account")).toBeInTheDocument();
    expect(
      screen.getByText("Authorize ChatGPT Starter with your ChatGPT subscription account."),
    ).toBeInTheDocument();
  });

  it("refreshes settings after a manual auth status check completes the flow", async () => {
    const user = userEvent.setup();
    const refreshedBootstrap = makeConfigBootstrap({
      providers: [
        {
          ...makeConfigBootstrap().providers[0],
        },
        {
          ...makeConfigBootstrap().providers[1],
          auth_status: {
            ...makeConfigBootstrap().providers[1].auth_status,
            session_status: "connected",
            has_session: true,
            can_refresh: true,
            email: "user@example.com",
            plan_type: "plus",
          },
        },
      ],
    });
    vi.mocked(fetchConfigBootstrap)
      .mockResolvedValueOnce(makeConfigBootstrap())
      .mockResolvedValueOnce(refreshedBootstrap)
      .mockResolvedValue(refreshedBootstrap);

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    expect(await screen.findByText("ChatGPT Main")).toBeInTheDocument();
    expect(screen.getByText("Not connected")).toBeInTheDocument();

    await openProviderActionMenu(user, "ChatGPT Main");
    await user.click(screen.getByRole("menuitem", { name: "Connect" }));
    await user.click(screen.getByRole("button", { name: "Start browser sign-in" }));
    await user.click(screen.getByRole("button", { name: "Check status" }));

    expect(await screen.findByText(/Connected as user@example.com/)).toBeInTheDocument();
    expect((await screen.findAllByText(/user@example\.com/)).length).toBeGreaterThanOrEqual(1);
    expect(fetchConfigBootstrap).toHaveBeenCalledTimes(2);
  });

  it("allows closing the auth modal while completion refresh is still in flight", async () => {
    const user = userEvent.setup();
    let resolveRefresh!: (value: ConfigBootstrapPayload) => void;
    const pendingRefresh = new Promise<ConfigBootstrapPayload>((resolve) => {
      resolveRefresh = resolve;
    });
    vi.mocked(fetchConfigBootstrap)
      .mockResolvedValueOnce(makeConfigBootstrap())
      .mockReturnValueOnce(pendingRefresh)
      .mockResolvedValue(makeConfigBootstrap());

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    expect(await screen.findByText("ChatGPT Main")).toBeInTheDocument();
    await openProviderActionMenu(user, "ChatGPT Main");
    await user.click(screen.getByRole("menuitem", { name: "Connect" }));
    await user.click(screen.getByRole("button", { name: "Start browser sign-in" }));
    await user.click(screen.getByRole("button", { name: "Check status" }));

    expect(await screen.findByText(/Connected as user@example.com/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Done" })).toBeEnabled();
    await user.click(screen.getByRole("button", { name: "Done" }));
    await waitFor(() =>
      expect(screen.queryByText("Connect ChatGPT account")).not.toBeInTheDocument(),
    );

    resolveRefresh(makeConfigBootstrap());
  });

  it("refreshes and disconnects provider auth from the provider card", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        providers: [
          makeConfigBootstrap().providers[0],
          {
            ...makeConfigBootstrap().providers[1],
            auth_status: {
              ...makeConfigBootstrap().providers[1].auth_status,
              session_status: "connected",
              has_session: true,
              can_refresh: true,
            },
          },
        ],
      }),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    await screen.findByText("ChatGPT Main");
    await openProviderActionMenu(user, "ChatGPT Main");
    await user.click(screen.getByRole("menuitem", { name: "Refresh" }));
    await waitFor(() =>
      expect(refreshProviderAuth).toHaveBeenCalledWith("chatgpt-main"),
    );

    await openProviderActionMenu(user, "ChatGPT Main");
    await user.click(screen.getByRole("menuitem", { name: "Disconnect" }));
    await waitFor(() =>
      expect(logoutProviderAuth).toHaveBeenCalledWith("chatgpt-main"),
    );
  });

  it("does not show usage limits for connected X account providers", async () => {
    const user = userEvent.setup();
    const bootstrap = makeConfigBootstrap({
      providers: [...makeConfigBootstrap().providers, makeXaiAccountProvider()],
    });
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      withXaiMetadata(bootstrap, false),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Providers");
    await screen.findByText("X Account");
    await openProviderActionMenu(user, "X Account");

    expect(
      screen.queryByRole("menuitem", { name: "Usage" }),
    ).not.toBeInTheDocument();
    expect(fetchProviderUsageLimits).not.toHaveBeenCalled();
  });
});
