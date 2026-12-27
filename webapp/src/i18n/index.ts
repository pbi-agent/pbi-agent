import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import en from "./en.json";
import fr from "./fr.json";

declare module "i18next" {
  interface CustomTypeOptions {
    defaultNS: "navigation";
    resources: typeof en;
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
  resources: { en, fr: fr satisfies typeof en },
  defaultNS: "navigation",
  ns: ["navigation", "settings"],
  lng: "en",
  fallbackLng: "en",
  initAsync: false,
  interpolation: { escapeValue: false }, // React escapes text.
});

export { i18n };
