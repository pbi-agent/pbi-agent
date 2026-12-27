import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import englishUI from "./en-ui.json";
import frenchUI from "./fr-ui.json";
import en from "./en.json";
import fr from "./fr.json";

declare module "i18next" {
  interface CustomTypeOptions {
    defaultNS: "navigation";
    resources: typeof en & { ui: typeof englishUI };
  }
}

export type LanguagePreference = "system" | "en" | "fr";

export function browserLanguage(languages: readonly string[]): "en" | "fr" {
  for (const tag of languages) {
    const language = tag.split("-")[0].toLowerCase();
    if (language === "fr" || language === "en") return language;
  }
  return "en";
}

void i18n.use(initReactI18next).init({
  resources: {
    en: { ...en, ui: englishUI },
    fr: { ...fr satisfies typeof en, ui: frenchUI satisfies typeof englishUI },
  },
  defaultNS: "navigation",
  ns: ["navigation", "settings", "ui"],
  lng: "en",
  fallbackLng: "en",
  initAsync: false,
  interpolation: { escapeValue: false }, // React escapes text.
});

export { i18n };

export const msg = i18n.getFixedT(null, "ui");
export type UIMessage = typeof msg;
