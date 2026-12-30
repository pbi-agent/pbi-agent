import {
  setupSettingsPage,
  installNotificationMock,
  installColorSchemeMatchMedia,
  openSettingsTab,
  selectRadixOption,
} from "./SettingsPage.setup";
import userEvent from "@testing-library/user-event";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { TooltipProvider } from "../ui/tooltip";
import { SettingsPage } from "./SettingsPage";
import { ThemeProvider } from "../ThemeProvider";
import { renderWithProviders } from "../../test/render";
import {
  ApiError,
  changeKeepAwakeSettings,
  changeTodoSettings,
  fetchAgentCandidates,
  fetchCommandCandidates,
  fetchConfigBootstrap,
  fetchSkillCandidates,
  installCommand,
  updateUserProfile,
} from "../../api";
import {
  readNotificationPreferences,
  setNotificationPreferences,
} from "../../lib/notificationPreferences";

import { makeConfigBootstrap } from "./SettingsPage.fixtures";
describe("SettingsPage", () => {
  setupSettingsPage();

  it("finds interactive mode in Preferences and saves the switch locally", async () => {
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage />);
    await user.type(await screen.findByRole("searchbox", { name: "Search settings" }), "interactive mode");
    await user.click(screen.getByRole("button", { name: "Preferences" }));
    const toggle = screen.getByRole("switch", { name: "Interactive mode" });
    expect(toggle).toBeChecked();
    await user.click(toggle);
    expect(toggle).not.toBeChecked();
    expect(window.localStorage.getItem("pbi-agent.interactive-mode")).toBe("false");
  });

  it("finds tool history in Preferences and saves it locally", async () => {
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage />);
    await user.type(await screen.findByRole("searchbox", { name: "Search settings" }), "tool history");
    await user.click(screen.getByRole("button", { name: "Preferences" }));
    const toggle = screen.getByRole("switch", { name: "Tool history" });
    expect(toggle).toHaveAttribute("aria-keyshortcuts", "Alt+Shift+H");
    expect(toggle).not.toBeChecked();
    await user.click(toggle);
    expect(toggle).toBeChecked();
    expect(window.localStorage.getItem("pbi-agent.include-tool-history")).toBe("true");
    await user.keyboard("{Alt>}{Shift>}h{/Shift}{/Alt}");
    expect(toggle).not.toBeChecked();
    expect(window.localStorage.getItem("pbi-agent.include-tool-history")).toBe("false");
  });

  it("toggles tracking below New sessions in Preferences", async () => {
    const user = userEvent.setup();
    vi.mocked(changeTodoSettings).mockImplementation((enabled) => Promise.resolve({ enabled }));
    renderWithProviders(<SettingsPage />);
    await openSettingsTab(user, "Preferences");
    expect(document.getElementById("settings-new-sessions")?.nextElementSibling).toHaveAttribute("id", "settings-todo");
    const toggle = await screen.findByRole("switch", { name: "Track multi-step work" });
    await waitFor(() => expect(toggle).toBeChecked());
    await user.click(toggle);
    await waitFor(() => expect(toggle).not.toBeChecked());
    await user.click(toggle);
    await waitFor(() => expect(toggle).toBeChecked());
    expect(vi.mocked(changeTodoSettings).mock.calls.map(([enabled]) => enabled)).toEqual([false, true]);
  });

  it("finds Keep computer awake by search and turns it off", async () => {
    const user = userEvent.setup();
    vi.mocked(changeKeepAwakeSettings).mockImplementation((enabled) => Promise.resolve({ enabled }));
    renderWithProviders(<SettingsPage />);
    await user.type(await screen.findByRole("searchbox", { name: "Search settings" }), "awake");
    await user.click(screen.getByRole("button", { name: "Keep computer awake" }));
    const toggle = screen.getByRole("switch", { name: "Keep computer awake" });
    await waitFor(() => expect(toggle).toBeChecked());
    await user.click(toggle);
    await waitFor(() => expect(toggle).not.toBeChecked());
    expect(vi.mocked(changeKeepAwakeSettings).mock.calls[0][0]).toBe(false);
  });

  it("opens the todo deep link inside Preferences", async () => {
    renderWithProviders(<SettingsPage />, { route: "/settings?tab=todo" });
    expect(await screen.findByRole("button", { name: "Preferences" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("switch", { name: "Track multi-step work" })).toBeVisible();
  });

  it.each(["todo", "multi-step"])("finds tracking in Preferences by searching %s", async (term) => {
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage />);
    await user.type(await screen.findByRole("searchbox", { name: "Search settings" }), term);
    await user.click(screen.getByRole("button", { name: "Todo tracking" }));
    expect(screen.getByRole("button", { name: "Preferences" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("switch", { name: "Track multi-step work" })).toBeVisible();
  });

  it("renders notification controls with desktop and sound disabled by default", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Notifications");

    const desktopSwitch = await screen.findByRole("switch", {
      name: /desktop notifications/i,
    });
    const soundSwitch = screen.getByRole("switch", {
      name: /sound notifications/i,
    });

    expect(desktopSwitch).not.toBeChecked();
    expect(soundSwitch).not.toBeChecked();
    expect(screen.getByText(/approvals, input requests and completed work/i)).toBeInTheDocument();
  });

  it("renders theme choices in the appearance tab", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Preferences");

    expect(screen.getByRole("radio", { name: "System theme" })).toHaveAttribute(
      "data-theme-option",
      "system",
    );
    expect(screen.getByRole("radio", { name: "Prism theme" })).toHaveAttribute(
      "data-theme-option",
      "prism",
    );
    expect(screen.getByRole("radio", { name: "Light theme" })).toHaveAttribute(
      "data-theme-option",
      "light",
    );
    expect(screen.getByRole("radio", { name: "Dark theme" })).toHaveAttribute(
      "data-theme-option",
      "dark",
    );
  });

  it("edits the browser-stored paste snippet limit in the appearance tab", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Preferences");

    const limitInput = screen.getByRole("spinbutton", { name: "Paste snippet limit" });
    expect(limitInput).toHaveValue(100);
    expect(window.localStorage.getItem("pbi-agent.paste-snippet-limit")).toBeNull();

    await user.clear(limitInput);
    await user.type(limitInput, "250");

    expect(limitInput).toHaveValue(250);
    expect(window.localStorage.getItem("pbi-agent.paste-snippet-limit")).toBe("250");
  });

  it.each([
    ["dark", true],
    ["light", false],
  ] as const)(
    "defaults to System and applies the system %s preference",
    async (resolvedTheme, matchesDark) => {
      const user = userEvent.setup();
      installColorSchemeMatchMedia(matchesDark);

      renderWithProviders(
        <ThemeProvider>
          <SettingsPage />
        </ThemeProvider>,
      );

      await waitFor(() =>
        expect(document.documentElement.dataset.theme).toBe(resolvedTheme),
      );

      await openSettingsTab(user, "Preferences");
      const systemThemeOption = screen.getByRole("radio", {
        name: "System theme",
      });
      expect(systemThemeOption).toHaveAttribute("data-state", "on");
      expect(systemThemeOption).toHaveAttribute("aria-checked", "true");
    },
  );

  it("updates the active theme when the system preference changes", async () => {
    const user = userEvent.setup();
    const colorScheme = installColorSchemeMatchMedia(false);

    renderWithProviders(
      <ThemeProvider>
        <SettingsPage />
      </ThemeProvider>,
    );

    await openSettingsTab(user, "Preferences");
    expect(screen.getByRole("radio", { name: "System theme" })).toHaveAttribute(
      "aria-checked",
      "true",
    );

    await waitFor(() => expect(document.documentElement.dataset.theme).toBe("light"));

    act(() => colorScheme.setMatchesDark(true));
    await waitFor(() => expect(document.documentElement.dataset.theme).toBe("dark"));
    expect(document.documentElement).toHaveClass("dark");

    act(() => colorScheme.setMatchesDark(false));
    await waitFor(() => expect(document.documentElement.dataset.theme).toBe("light"));
    expect(document.documentElement).not.toHaveClass("dark");
  });

  it("keeps an existing saved theme instead of defaulting to System", async () => {
    const user = userEvent.setup();
    const colorScheme = installColorSchemeMatchMedia(false);
    window.localStorage.setItem("pbi-agent-theme", "prism");

    renderWithProviders(
      <ThemeProvider>
        <SettingsPage />
      </ThemeProvider>,
    );

    await waitFor(() => expect(document.documentElement.dataset.theme).toBe("prism"));

    await openSettingsTab(user, "Preferences");
    const prismThemeOption = screen.getByRole("radio", { name: "Prism theme" });
    expect(prismThemeOption).toHaveAttribute("data-state", "on");
    expect(prismThemeOption).toHaveAttribute("aria-checked", "true");

    act(() => colorScheme.setMatchesDark(true));
    expect(document.documentElement.dataset.theme).toBe("prism");
  });

  it.each([
    ["Prism theme", "prism", false, true],
    ["Light theme", "light", false, true],
    ["Dark theme", "dark", true, false],
  ] as const)(
    "persists %s and stops following system changes",
    async (optionName, selectedTheme, initialMatchesDark, nextMatchesDark) => {
      const user = userEvent.setup();
      const colorScheme = installColorSchemeMatchMedia(initialMatchesDark);

      renderWithProviders(
        <ThemeProvider>
          <SettingsPage />
        </ThemeProvider>,
      );

      await openSettingsTab(user, "Preferences");
      const themeOption = screen.getByRole("radio", { name: optionName });

      await user.click(themeOption);

      await waitFor(() =>
        expect(document.documentElement.dataset.theme).toBe(selectedTheme),
      );
      expect(window.localStorage.getItem("pbi-agent-theme")).toBe(selectedTheme);
      expect(themeOption).toHaveAttribute("data-state", "on");
      expect(themeOption).toHaveAttribute("aria-checked", "true");

      act(() => colorScheme.setMatchesDark(nextMatchesDark));
      expect(document.documentElement.dataset.theme).toBe(selectedTheme);
    },
  );

  it("requests browser permission from the desktop notification control", async () => {
    const user = userEvent.setup();
    const notificationMock = installNotificationMock("granted");

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Notifications");

    await user.click(await screen.findByRole("switch", {
      name: /desktop notifications/i,
    }));

    await waitFor(() =>
      expect(notificationMock.requestPermission).toHaveBeenCalledTimes(1),
    );
    expect(readNotificationPreferences().desktopEnabled).toBe(true);
  });

  it("keeps desktop notifications disabled when browser permission is denied", async () => {
    const user = userEvent.setup();
    installNotificationMock("denied");

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Notifications");

    await user.click(await screen.findByRole("switch", {
      name: /desktop notifications/i,
    }));

    await waitFor(() =>
      expect(readNotificationPreferences().desktopEnabled).toBe(false),
    );
  });

  it("persists the sound notification setting and reveals the sound picker", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Notifications");

    expect(
      screen.queryByRole("combobox", { name: /notification sound/i }),
    ).not.toBeInTheDocument();

    await user.click(await screen.findByRole("switch", {
      name: /sound notifications/i,
    }));

    expect(readNotificationPreferences().soundEnabled).toBe(true);
    expect(
      screen.getByRole("combobox", { name: /notification sound/i }),
    ).toBeInTheDocument();
  });

  it("persists the selected notification sound", async () => {
    const user = userEvent.setup();
    setNotificationPreferences({ soundEnabled: true });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Notifications");

    await selectRadixOption(
      user,
      await screen.findByRole("combobox", { name: /notification sound/i }),
      "Pulse",
    );

    expect(readNotificationPreferences().soundId).toBe("pulse");
  });

  it("hides notification sound selection and preview when sounds are disabled", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Notifications");

    await screen.findByRole("switch", { name: /sound notifications/i });

    expect(
      screen.queryByRole("combobox", { name: /notification sound/i }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /preview notification sound/i }),
    ).not.toBeInTheDocument();
  });

  it("previews the selected notification sound when sounds are enabled", async () => {
    const user = userEvent.setup();
    const start = vi.fn();
    const stop = vi.fn();
    const connect = vi.fn();
    const setValueAtTime = vi.fn();
    const exponentialRampToValueAtTime = vi.fn();
    setNotificationPreferences({ soundEnabled: true, soundId: "pop" });

    class AudioContextMock {
      state = "running" as AudioContextState;
      currentTime = 1;
      destination = {} as AudioDestinationNode;
      close = vi.fn();
      resume = vi.fn();

      createOscillator() {
        return {
          type: "sine" as OscillatorType,
          frequency: { setValueAtTime, exponentialRampToValueAtTime },
          connect,
          start,
          stop,
          addEventListener: vi.fn((_event: string, callback: () => void) => callback()),
        };
      }

      createGain() {
        return {
          gain: { setValueAtTime, exponentialRampToValueAtTime },
          connect,
        };
      }
    }

    Object.defineProperty(window, "AudioContext", {
      configurable: true,
      writable: true,
      value: AudioContextMock,
    });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Notifications");

    await user.click(
      await screen.findByRole("button", { name: /preview notification sound/i }),
    );

    expect(start).toHaveBeenCalled();
    expect(stop).toHaveBeenCalledTimes(start.mock.calls.length);
  });

  it("shows command cards with skill-style metadata and previews markdown", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        commands: [
          {
            id: "review",
            name: "Review",
            slash_alias: "/review",
            description: "Review Mode",
            path: ".agents/commands/review.md",
            model_profile_id: "analysis",
            allowed_tools: ["read_media", "shell"],
            skills: ["fastapi", "shadcn"],
            sub_agents: ["confidence-checker", "fixer"],
            instructions:
              "# Review Mode\n\nReview proposed code changes.\n\n- Bugs\n- Tests",
          },
        ],
      }),
    );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Commands");

    expect(await screen.findByText("Review")).toBeInTheDocument();
    expect(screen.getByText("Review Mode")).toBeInTheDocument();
    const commandCard = screen.getByText("Review Mode").closest("[data-settings-command-card]");
    expect(commandCard).not.toBeNull();
    expect(within(commandCard as HTMLElement).queryByText("/review")).not.toBeInTheDocument();
    expect(
      within(commandCard as HTMLElement).queryByText("Tools: read_media, shell"),
    ).not.toBeInTheDocument();
    expect(
      within(commandCard as HTMLElement).queryByText("Skills: fastapi, shadcn"),
    ).not.toBeInTheDocument();
    expect(
      within(commandCard as HTMLElement).queryByText(
        "Sub-agents: confidence-checker, fixer",
      ),
    ).not.toBeInTheDocument();
    expect(
      within(commandCard as HTMLElement).queryByText("Profile: analysis"),
    ).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Preview Review" }));

    const dialog = await screen.findByRole("dialog", { name: "Review" });
    expect(within(dialog).getByText("/review")).toBeInTheDocument();
    expect(within(dialog).getByText("Profile: analysis")).toBeInTheDocument();
    expect(within(dialog).getByText("Tools: read_media, shell")).toBeInTheDocument();
    expect(within(dialog).getByText("Skills: fastapi, shadcn")).toBeInTheDocument();
    expect(
      within(dialog).getByText("Sub-agents: confidence-checker, fixer"),
    ).toBeInTheDocument();
    expect(within(dialog).getByRole("heading", { name: "Review Mode" })).toBeInTheDocument();
    expect(within(dialog).getByText("Review proposed code changes.")).toBeInTheDocument();
    expect(within(dialog).getByText("Bugs")).toBeInTheDocument();
  });

  it("does not fetch command candidates until the add command dialog opens", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Commands");

    expect(await screen.findByRole("heading", { name: "Commands" })).toBeInTheDocument();
    expect(
      screen.getByText(".agents/commands"),
    ).toBeInTheDocument();
    expect(screen.queryByText("Add Markdown files under")).not.toBeInTheDocument();
    expect(fetchCommandCandidates).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Add command" }));

    await waitFor(() => expect(fetchCommandCandidates).toHaveBeenCalledWith(null));
  });

  it("loads default command candidates when opening Add Command", async () => {
    const user = userEvent.setup();

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Commands");
    await user.click(await screen.findByRole("button", { name: "Add command" }));

    const dialog = await screen.findByRole("dialog", {
      name: "Add Project Command",
    });
    expect(await within(dialog).findByText("/repo-review")).toBeInTheDocument();
    expect(fetchCommandCandidates).toHaveBeenCalledWith(null);
  });

  it("keeps a long command catalog inside a viewport-bounded scroll body", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchCommandCandidates).mockResolvedValue({
      source: "https://github.com/pbi-agent/commands",
      ref: "main",
      candidates: Array.from({ length: 30 }, (_, index) => ({
        name: `Suggested command ${index + 1}`,
        command_id: `suggested-${index + 1}`,
        slash_alias: `/suggested-${index + 1}`,
        description: "A suggested project command",
        model_profile_id: null,
        subpath: null,
        installed: false,
      })),
    });

    renderWithProviders(<SettingsPage />);
    await openSettingsTab(user, "Commands");
    await user.click(await screen.findByRole("button", { name: "Add command" }));

    const dialog = await screen.findByRole("dialog", {
      name: "Add Project Command",
    });
    const lastCommand = await within(dialog).findByText("/suggested-30");

    // jsdom cannot measure overflow; guard the layout contract that allows
    // the body to shrink and scroll while the dialog header stays visible.
    expect(dialog).toHaveClass(
      "flex",
      "flex-col",
      "max-h-dvh",
      "overflow-hidden",
    );
    const scrollBody = lastCommand.closest(".overflow-y-auto");
    expect(scrollBody).toHaveClass("min-h-0");
    expect(scrollBody?.parentElement).toBe(dialog);
    expect(scrollBody).toContainElement(
      within(dialog).getByRole("textbox", { name: "Custom source" }),
    );
    const header = within(dialog)
      .getByRole("heading", { name: "Add Project Command" })
      .closest('[data-slot="dialog-header"]');
    expect(header).toHaveClass("shrink-0");
    expect(scrollBody).not.toContainElement(header as HTMLElement);
    expect(
      within(dialog).getAllByRole("button", { name: "Install" }),
    ).toHaveLength(30);
  });

  it.each([
    { tab: "Skills", element: "Skill" },
    { tab: "Agents", element: "Agent" },
  ])("keeps a long $tab catalog inside a viewport-bounded scroll body", async ({ tab, element }) => {
    const user = userEvent.setup();
    const candidates = Array.from({ length: 30 }, (_, index) => ({
      name: `suggested-${index + 1}`,
      agent_name: `suggested-${index + 1}`,
      description: "A suggested project element",
      model_profile_id: null,
      subpath: null,
      installed: false,
    }));
    const fetchCandidates = element === "Skill" ? fetchSkillCandidates : fetchAgentCandidates;
    vi.mocked(fetchCandidates).mockResolvedValue({
      source: `https://github.com/pbi-agent/${tab.toLowerCase()}`,
      ref: "main",
      candidates,
    });

    renderWithProviders(<SettingsPage />);
    await openSettingsTab(user, tab);
    await user.click(await screen.findByRole("button", { name: `Add ${element.toLowerCase()}` }));

    const dialog = await screen.findByRole("dialog", { name: `Add Project ${element}` });
    const lastCandidate = await within(dialog).findByText("suggested-30");
    // jsdom cannot measure overflow; assert the shrink/scroll layout contract.
    expect(dialog).toHaveClass("flex", "flex-col", "max-h-dvh", "overflow-hidden");
    const scrollBody = lastCandidate.closest(".overflow-y-auto");
    expect(scrollBody).toHaveClass("min-h-0");
    expect(scrollBody?.parentElement).toBe(dialog);
    expect(scrollBody).toContainElement(
      within(dialog).getByRole("textbox", { name: "Custom source" }),
    );
    const header = within(dialog)
      .getByRole("heading", { name: `Add Project ${element}` })
      .closest('[data-slot="dialog-header"]');
    expect(header).toHaveClass("shrink-0");
    expect(scrollBody).not.toContainElement(header as HTMLElement);
    expect(within(dialog).getAllByRole("button", { name: "Install" })).toHaveLength(30);
  });

  it("installs a selected command, refetches settings, and keeps the dialog open", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap)
      .mockResolvedValueOnce(makeConfigBootstrap())
      .mockResolvedValue(
        makeConfigBootstrap({
          config_revision: "rev-2",
          commands: [
            {
              id: "repo-review",
              name: "Repo Review",
              slash_alias: "/repo-review",
              description: "Review repository changes",
              instructions: "# Repo Review\n\nReview repository changes.",
              path: ".agents/commands/repo-review.md",
              model_profile_id: null,
              allowed_tools: null,
              skills: null,
              sub_agents: null,
            },
          ],
        }),
      );

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Commands");
    await user.click(await screen.findByRole("button", { name: "Add command" }));
    const dialog = await screen.findByRole("dialog", {
      name: "Add Project Command",
    });
    await within(dialog).findByText("/repo-review");
    await user.click(within(dialog).getByRole("button", { name: "Install" }));

    await waitFor(() =>
      expect(installCommand).toHaveBeenCalledWith({
        source: "https://github.com/pbi-agent/commands",
        command_name: "repo-review",
      }),
    );
    await waitFor(() => expect(fetchConfigBootstrap).toHaveBeenCalledTimes(2));
    expect(
      await screen.findByRole("button", { name: /^Preview repo.review$/i, hidden: true }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("dialog", { name: "Add Project Command" }),
    ).toBeInTheDocument();
    expect(await within(dialog).findByText("Installed")).toBeInTheDocument();
  });

  it("reveals Replace existing on command install conflict and retries with force", async () => {
    const user = userEvent.setup();
    vi.mocked(installCommand)
      .mockRejectedValueOnce(new ApiError("Command already installed", 409))
      .mockResolvedValueOnce({
        installed: {
          command_id: "repo-review",
          slash_alias: "/repo-review",
          install_path: ".agents/commands/repo-review.md",
          source: "https://github.com/pbi-agent/commands",
          ref: null,
          subpath: null,
        },
        commands: [
          {
            id: "repo-review",
            name: "Repo Review",
            slash_alias: "/repo-review",
            description: "Review repository changes",
            instructions: "# Repo Review\n\nReview repository changes.",
            path: ".agents/commands/repo-review.md",
            model_profile_id: null,
            allowed_tools: null,
            skills: null,
            sub_agents: null,
          },
        ],
        config_revision: "rev-2",
      });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Commands");
    await user.click(await screen.findByRole("button", { name: "Add command" }));
    const dialog = await screen.findByRole("dialog", {
      name: "Add Project Command",
    });
    await within(dialog).findByText("/repo-review");
    await user.click(within(dialog).getByRole("button", { name: "Install" }));

    expect(await within(dialog).findByText("Command already installed")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Replace existing" }));

    await waitFor(() =>
      expect(installCommand).toHaveBeenLastCalledWith({
        source: "https://github.com/pbi-agent/commands",
        command_name: "repo-review",
        force: true,
      }),
    );
  });

  it("browses command candidates from a custom source", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchCommandCandidates)
      .mockResolvedValueOnce({
        source: "https://github.com/pbi-agent/commands",
        ref: null,
        candidates: [],
      })
      .mockResolvedValueOnce({
        source: "owner/private-repo",
        ref: "main",
        candidates: [
          {
            name: "Private Review",
            command_id: "private-review",
            slash_alias: "/private-review",
            description: "Private review workflow",
            model_profile_id: "analysis",
            subpath: "commands/private-review.md",
            installed: false,
          },
        ],
      });

    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Commands");
    await user.click(await screen.findByRole("button", { name: "Add command" }));
    const dialog = await screen.findByRole("dialog", {
      name: "Add Project Command",
    });
    await waitFor(() => expect(fetchCommandCandidates).toHaveBeenCalledWith(null));

    await user.type(
      within(dialog).getByLabelText("Custom source"),
      "owner/private-repo",
    );
    await user.click(within(dialog).getByRole("button", { name: "Browse" }));

    await waitFor(() =>
      expect(fetchCommandCandidates).toHaveBeenLastCalledWith("owner/private-repo"),
    );
    expect(await within(dialog).findByText("/private-review")).toBeInTheDocument();
    expect(within(dialog).getByText("Profile: analysis")).toBeInTheDocument();
  });

  it("shows settings navigation in the requested grouping order", async () => {
    renderWithProviders(<SettingsPage />);

    expect(
      await screen.findByText("Models", {
        selector: "[data-settings-nav-group-label]",
      }),
    ).toBeInTheDocument();

    const groups = Array.from(document.querySelectorAll("[data-settings-nav-group]"));
    expect(
      groups.map((group) =>
        group.querySelector("[data-settings-nav-group-label]")?.textContent,
      ),
    ).toEqual(["General", "Models", "Project", "System"]);
    expect(
      groups.map((group) =>
        Array.from(group.querySelectorAll("[data-settings-nav-label]")).map(
          (item) => item.textContent,
        ),
      ),
    ).toEqual([
      ["Profile", "Preferences", "Notifications"],
      ["Providers", "Model profiles", "Model assignments", "Speech-to-text"],
      ["Extensions", "Hooks", "Channels"],
      ["Computer use", "Data retention"],
    ]);
  });

  it("filters settings sections and restores navigation after selection", async () => {
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage />);
    const search = await screen.findByRole("searchbox", { name: "Search settings" });
    await user.type(search, "xyz");
    expect(screen.getByText("No matching sections")).toBeVisible();
    await user.clear(search);
    await user.type(search, "paste");
    expect(screen.queryByRole("button", { name: "Providers" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Preferences" }));
    expect(screen.getByRole("heading", { name: "Preferences" })).toBeVisible();
    expect(search).toHaveValue("");
    expect(screen.getByRole("button", { name: "Providers" })).toBeVisible();
  });

  it("opens nested settings from search and preserves legacy deep links", async () => {
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage />, { route: "/settings?tab=titles" });
    expect(await screen.findByRole("button", { name: "Model assignments" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("switch", { name: "Title generation" })).toBeVisible();
    expect(screen.getByRole("combobox", { name: "Prompt enhancement model profile" })).toBeVisible();
    const search = screen.getByRole("searchbox", { name: "Search settings" });
    await user.type(search, "skills");
    await user.click(screen.getByRole("button", { name: "Skills" }));
    expect(screen.getByRole("tab", { name: "Skills" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("button", { name: "Extensions" })).toHaveAttribute("aria-pressed", "true");
  });

  it("collapses the mobile menu and restores focus after choosing a section", async () => {
    const user = userEvent.setup();
    renderWithProviders(<SettingsPage />);
    const toggle = await screen.findByRole("button", { name: "Choose section: Providers" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    await user.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    await user.click(screen.getByRole("button", { name: "Model profiles" }));
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(toggle).toHaveAccessibleName("Choose section: Model profiles");
    expect(toggle).toHaveFocus();
  });

  it("closes Settings only when clicking outside the form", async () => {
    const user = userEvent.setup();
    const close = vi.fn();
    renderWithProviders(<SettingsPage onClose={close} />);
    await user.click(await screen.findByRole("heading", { name: "Providers" }));
    await user.click(screen.getByRole("searchbox", { name: "Search settings" }));
    expect(close).not.toHaveBeenCalled();
    await user.click(document.querySelector("[data-settings-backdrop]")!);
    expect(close).toHaveBeenCalledOnce();
  });

  it("uses Escape to dismiss a nested dialog before closing Settings", async () => {
    const user = userEvent.setup();
    const close = vi.fn();
    renderWithProviders(<SettingsPage onClose={close} />);
    await user.click(await screen.findByRole("button", { name: "Add provider" }));
    expect(await screen.findByRole("dialog")).toBeVisible();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(close).not.toHaveBeenCalled();
    await user.keyboard("{Escape}");
    expect(close).toHaveBeenCalledOnce();
  });

  it("opens the Providers settings tab by default", async () => {
    renderWithProviders(<SettingsPage />);

    expect(
      await screen.findByRole("button", { name: "Add provider" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("main", { name: "Settings" })).toBeVisible();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(
      screen.getByRole("button", { name: "Providers" }),
    ).toHaveAttribute("aria-pressed", "true");
    expect(
      screen.queryByRole("button", { name: "Add profile" }),
    ).not.toBeInTheDocument();
  });

  it("opens the tab in the URL and falls back when it is unknown", async () => {
    const { unmount } = renderWithProviders(<SettingsPage />, { route: "/settings?tab=appearance" });
    expect(await screen.findByRole("button", { name: "Preferences" })).toHaveAttribute("aria-pressed", "true");
    unmount();
    renderWithProviders(<SettingsPage />, { route: "/settings?tab=nope" });
    expect(await screen.findByRole("button", { name: "Providers" })).toHaveAttribute("aria-pressed", "true");
  });

  it("puts the selected tab in the URL without losing where Settings was opened from", async () => {
    const user = userEvent.setup();
    const origin = { settingsOrigin: { pathname: "/board" } };
    const router = createMemoryRouter(
      [{ path: "*", element: <QueryClientProvider client={new QueryClient()}><TooltipProvider><SettingsPage /></TooltipProvider></QueryClientProvider> }],
      { initialEntries: ["/board", { pathname: "/settings", state: origin }] },
    );
    render(<RouterProvider router={router} />);
    await openSettingsTab(user, "Preferences");
    expect(router.state.location.search).toBe("?tab=appearance");
    expect(router.state.location.state).toEqual(origin);
    await act(() => router.navigate(-1));
    expect(router.state.location.pathname).toBe("/board");
  });

  it("loads and saves the global user profile", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(
      makeConfigBootstrap({
        user_profile: {
          preferred_name: "Ada",
          role: "Staff engineer",
          about: "Builds developer tools.",
          preferences: "Prefer concise answers.",
          instructions: "Always report validation.",
        },
      }),
    );
    renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Profile");

    expect(await screen.findByLabelText("Preferred name")).toHaveValue("Ada");
    expect(screen.getByLabelText("Role or occupation")).toHaveValue(
      "Staff engineer",
    );
    expect(screen.getByLabelText("About you")).toHaveValue(
      "Builds developer tools.",
    );
    const preferences = screen.getByLabelText("Preferences");
    await user.clear(preferences);
    await user.type(preferences, "Lead with the outcome.");
    await openSettingsTab(user, "Providers");
    await openSettingsTab(user, "Profile");
    expect(screen.getByLabelText("Preferences")).toHaveValue(
      "Lead with the outcome.",
    );
    const instructions = screen.getByLabelText("Global instructions");
    await user.clear(instructions);
    await user.type(instructions, "Preserve project conventions.");
    await user.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(updateUserProfile).toHaveBeenCalledWith(
        {
          preferred_name: "Ada",
          role: "Staff engineer",
          about: "Builds developer tools.",
          preferences: "Lead with the outcome.",
          instructions: "Preserve project conventions.",
        },
        "rev-1",
      );
    });
  });

  it("preserves global profile edits after a revision conflict", async () => {
    const user = userEvent.setup();
    const initial = makeConfigBootstrap({
      user_profile: {
        preferred_name: "Ada",
        role: "",
        about: "",
        preferences: "",
        instructions: "Keep my draft.",
      },
    });
    const changedOnDisk = makeConfigBootstrap({
      config_revision: "rev-2",
      user_profile: {
        preferred_name: "Grace",
        role: "",
        about: "",
        preferences: "",
        instructions: "Changed elsewhere.",
      },
    });
    vi.mocked(fetchConfigBootstrap)
      .mockResolvedValueOnce(initial)
      .mockResolvedValue(changedOnDisk);
    vi.mocked(updateUserProfile).mockRejectedValueOnce(
      new ApiError("Config has changed on disk.", 409),
    );
    vi.mocked(updateUserProfile).mockResolvedValueOnce({
      user_profile: {
        preferred_name: "Ada",
        role: "",
        about: "",
        preferences: "",
        instructions: "Unsaved local instructions.",
      },
      config_revision: "rev-3",
    });
    const { queryClient } = renderWithProviders(<SettingsPage />);

    await openSettingsTab(user, "Profile");
    const instructions = await screen.findByLabelText("Global instructions");
    await user.clear(instructions);
    await user.type(instructions, "Unsaved local instructions.");
    act(() => {
      queryClient.setQueryData(["config-bootstrap"], changedOnDisk);
    });
    await user.click(screen.getByRole("button", { name: "Save" }));

    expect(updateUserProfile).toHaveBeenNthCalledWith(
      1,
      expect.objectContaining({
        preferred_name: "Ada",
        instructions: "Unsaved local instructions.",
      }),
      "rev-1",
    );
    expect(
      await screen.findByText(
        "Settings were changed while you were editing. Please review and resubmit.",
      ),
    ).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByLabelText("Global instructions")).toHaveValue(
        "Unsaved local instructions.",
      ),
    );
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(updateUserProfile).toHaveBeenNthCalledWith(
        2,
        expect.objectContaining({
          preferred_name: "Ada",
          instructions: "Unsaved local instructions.",
        }),
        "rev-2",
      ),
    );
  });
});
