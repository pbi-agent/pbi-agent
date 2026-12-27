import { createContext, useContext, useLayoutEffect, useState, type ReactNode } from "react";
import { browserLanguage, i18n, type LanguagePreference } from "./index";

const STORAGE_KEY = "pbi-agent-language";
const LanguageContext = createContext<{
  preference: LanguagePreference;
  setPreference: (value: LanguagePreference) => void;
}>({ preference: "system", setPreference: () => {} });

function readPreference(): LanguagePreference {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved === "en" || saved === "fr") return saved;
  } catch {
    // Storage may be disabled by the browser.
  }
  return "system";
}

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [preference, setPreference] = useState(readPreference);
  useLayoutEffect(() => {
    function apply() {
      const language = preference === "system"
        ? browserLanguage(navigator.languages?.length ? navigator.languages : [navigator.language])
        : preference;
      document.documentElement.lang = language;
      if (language !== i18n.language) void i18n.changeLanguage(language);
    }
    apply();
    try {
      localStorage.setItem(STORAGE_KEY, preference);
    } catch {
      // Still allow switching for this page.
    }
    if (preference !== "system") return;
    window.addEventListener("languagechange", apply);
    return () => window.removeEventListener("languagechange", apply);
  }, [preference]);

  return <LanguageContext value={{ preference, setPreference }}>{children}</LanguageContext>;
}

export function useLanguage() {
  return useContext(LanguageContext);
}
