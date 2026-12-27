import { useTranslation } from "react-i18next";
import { useLanguage } from "../../i18n/LanguageProvider";
import { useState } from "react";
import { CheckIcon, MonitorIcon, MoonStarIcon, PaletteIcon, SunIcon } from "lucide-react";
import { getPasteSnippetLimit, setPasteSnippetLimit } from "../../lib/pasteSnippets";
import { themeOptions, useTheme, type AppTheme } from "../ThemeProvider";
import { FieldHint } from "../shared/FieldHint";
import { SettingsPanel, SettingsSection } from "./settings-layout";
import { ToggleGroup, ToggleGroupItem } from "../ui/toggle-group";
import { Field, FieldGroup, FieldLabel } from "../ui/field";
import { Input } from "../ui/input";

const themeIcons = {
  system: MonitorIcon,
  prism: PaletteIcon,
  light: SunIcon,
  dark: MoonStarIcon,
} satisfies Record<AppTheme, typeof PaletteIcon>;

export function AppearanceSettingsSection() {
  const { t } = useTranslation("settings");
  const { preference, setPreference } = useLanguage();
  const { theme, setTheme } = useTheme();
  const [pasteSnippetLimit, setPasteSnippetLimitInput] = useState(() => String(getPasteSnippetLimit()));

  return (
    <SettingsSection>
      <SettingsPanel title={t("language")} description={t("languageHint")}>
        <ToggleGroup
          type="single"
          value={preference}
          onValueChange={(value) => {
            if (value === "system" || value === "en" || value === "fr") setPreference(value);
          }}
          variant="outline"
          spacing={2}
          className="grid w-full grid-cols-1 sm:grid-cols-3"
          aria-label={t("language")}
        >
          <ToggleGroupItem value="system">{t("system")}</ToggleGroupItem>
          <ToggleGroupItem value="en" lang="en">English</ToggleGroupItem>
          <ToggleGroupItem value="fr" lang="fr">Français</ToggleGroupItem>
        </ToggleGroup>
      </SettingsPanel>
      <SettingsPanel title={t("tabs.appearance")}>
        <ToggleGroup
          type="single"
          value={theme}
          onValueChange={(value) => {
            if (value) {
              setTheme(value as AppTheme);
            }
          }}
          variant="outline"
          spacing={2}
          className="grid w-full grid-cols-1 sm:grid-cols-2"
          aria-label={t("theme")}
        >
          {themeOptions.map((option) => {
            const Icon = themeIcons[option];
            const selected = theme === option;
            return (
              <ToggleGroupItem
                key={option}
                value={option}
                className="h-auto w-full"
                data-theme-option={option}
                aria-label={t("themeOption", { name: t(option) })}
              >
                <span className="flex w-full items-center gap-2 py-2 text-left font-medium">
                  <Icon data-icon="inline-start" aria-hidden="true" />
                  <span className="flex-1">{t(option)}</span>
                  {selected && <CheckIcon aria-hidden="true" />}
                </span>
              </ToggleGroupItem>
            );
          })}
        </ToggleGroup>
      </SettingsPanel>
      <SettingsPanel title={t("chatInput")} description={t("saved")}>
        <FieldGroup>
          <Field orientation="responsive" className="justify-between">
            <div className="flex items-center gap-1">
              <FieldLabel htmlFor="paste-snippet-limit">{t("pasteLimit")}</FieldLabel>
              <FieldHint label={t("pasteLimit")} accessibleName={t("pasteHelp")}>
                {t("pasteHint")}
              </FieldHint>
            </div>
            <Input
              id="paste-snippet-limit"
              type="number"
              min={0}
              step={1}
              inputMode="numeric"
              className="max-w-40"
              value={pasteSnippetLimit}
              onChange={(event) => {
                const value = event.target.value;
                setPasteSnippetLimitInput(value);
                if (/^\d+$/.test(value.trim())) {
                  setPasteSnippetLimit(Number(value.trim()));
                }
              }}
            />
          </Field>
        </FieldGroup>
      </SettingsPanel>
    </SettingsSection>
  );
}
