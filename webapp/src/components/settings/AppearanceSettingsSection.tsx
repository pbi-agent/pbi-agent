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
  const { theme, setTheme } = useTheme();
  const [pasteSnippetLimit, setPasteSnippetLimitInput] = useState(() => String(getPasteSnippetLimit()));

  return (
    <SettingsSection>
      <SettingsPanel title="Appearance">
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
          aria-label="Theme"
        >
          {themeOptions.map((option) => {
            const Icon = themeIcons[option.value];
            const selected = theme === option.value;
            return (
              <ToggleGroupItem
                key={option.value}
                value={option.value}
                className="h-auto w-full"
                data-theme-option={option.value}
                aria-label={`${option.label} theme`}
              >
                <span className="flex w-full items-center gap-2 py-2 text-left font-medium">
                  <Icon data-icon="inline-start" aria-hidden="true" />
                  <span className="flex-1">{option.label}</span>
                  {selected && <CheckIcon aria-hidden="true" />}
                </span>
              </ToggleGroupItem>
            );
          })}
        </ToggleGroup>
      </SettingsPanel>
      <SettingsPanel title="Chat input" description="Saved in this browser.">
        <FieldGroup>
          <Field orientation="responsive" className="justify-between">
            <div className="flex items-center gap-1">
              <FieldLabel htmlFor="paste-snippet-limit">Paste snippet limit</FieldLabel>
              <FieldHint label="Paste snippet limit">
                Pasted text longer than this many characters becomes a snippet card. The default is 100; 0 turns
                snippets off.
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
