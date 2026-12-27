import { setupSettingsPage } from "../components/settings/SettingsPage.setup";
import { act, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AppSidebarLayout } from "../components/AppSidebar";
import { SettingsPage } from "../components/settings/SettingsPage";
import { useSidebarStore } from "../hooks/useSidebar";
import { renderWithProviders } from "../test/render";
import { browserLanguage, i18n } from "./index";
import { LanguageProvider } from "./LanguageProvider";

function renderPreferences() {
  useSidebarStore.setState({ isOpen: true });
  return renderWithProviders(
    <LanguageProvider>
      <AppSidebarLayout contextPanel={<div />}>{null}</AppSidebarLayout>
      <SettingsPage />
    </LanguageProvider>,
    { route: "/settings?tab=appearance" },
  );
}

describe("language preferences", () => {
  setupSettingsPage();
  afterEach(async () => {
    vi.restoreAllMocks();
    localStorage.removeItem("pbi-agent-language");
    document.documentElement.lang = "en";
    await act(async () => { await i18n.changeLanguage("en"); });
  });

  it("uses the first supported language, defaulting to English", () => {
    expect(browserLanguage(["de", "FR-ca", "en"])).toBe("fr");
    expect(browserLanguage(["en-GB", "fr-FR"])).toBe("en");
    expect(browserLanguage(["ja", "it"])).toBe("en");
    expect(browserLanguage([])).toBe("en");
  });

  it("follows the browser live in System mode without remounting the settings page", async () => {
    localStorage.setItem("pbi-agent-language", "invalid");
    const languages = vi.spyOn(navigator, "languages", "get").mockReturnValue(["fr-BE"]);
    renderPreferences();
    expect(await screen.findByRole("radio", { name: "Système" })).toBeChecked();
    expect(document.documentElement.lang).toBe("fr");
    expect(screen.getByRole("link", { name: "Observabilité" })).toHaveAttribute("href", "/dashboard");
    const field = screen.getByRole("spinbutton", { name: "Seuil de création d’un extrait" });
    const user = userEvent.setup();
    await user.clear(field);
    await user.type(screen.getByPlaceholderText("Filtrer les sections"), "apparence");
    expect(screen.getByRole("button", { name: "Apparence" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Profil" })).not.toBeInTheDocument();
    languages.mockReturnValue(["en-US"]);
    act(() => { window.dispatchEvent(new Event("languagechange")); });
    expect(document.documentElement.lang).toBe("en");
    expect(screen.getByRole("spinbutton", { name: "Paste snippet limit" })).toBe(field);
    expect(field).toHaveValue(null);
    expect(screen.getByRole("link", { name: "Observability" })).toBeInTheDocument();
  });

  it("matches French groups and section names with or without accents", async () => {
    localStorage.setItem("pbi-agent-language", "fr");
    const user = userEvent.setup();
    renderPreferences();
    const filter = await screen.findByPlaceholderText("Filtrer les sections");
    await user.type(filter, "MODELES");
    expect(screen.getByRole("button", { name: "Fournisseurs" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Profil" })).not.toBeInTheDocument();
    await user.clear(filter);
    await user.type(filter, "dictee");
    expect(screen.getByRole("button", { name: "Dictée vocale" })).toBeInTheDocument();
    await user.clear(filter);
    await user.type(filter, "dictée");
    expect(screen.getByRole("button", { name: "Dictée vocale" })).toBeInTheDocument();
  });

  it("keeps explicit choices across reloads and resumes detection on System", async () => {
    const user = userEvent.setup();
    const languages = vi.spyOn(navigator, "languages", "get").mockReturnValue(["en"]);
    const page = renderPreferences();
    await user.click(await screen.findByRole("radio", { name: "Français" }));
    expect(screen.getByRole("heading", { name: "Paramètres" })).toBeInTheDocument();
    expect(localStorage.getItem("pbi-agent-language")).toBe("fr");
    page.unmount();
    await act(async () => { await i18n.changeLanguage("en"); });
    renderPreferences();
    expect(await screen.findByRole("radio", { name: "Français" })).toBeChecked();
    expect(document.documentElement.lang).toBe("fr");
    await user.click(screen.getByRole("radio", { name: "English" }));
    languages.mockReturnValue(["fr-CA"]);
    act(() => { window.dispatchEvent(new Event("languagechange")); });
    expect(document.documentElement.lang).toBe("en");
    await user.click(screen.getByRole("radio", { name: "System" }));
    expect(document.documentElement.lang).toBe("fr");
    expect(localStorage.getItem("pbi-agent-language")).toBe("system");
  });
});
