import { useState } from "react";
import { CheckIcon, MonitorIcon, MoonStarIcon, PaletteIcon, SunIcon } from "lucide-react";
import { getPasteSnippetLimit, setPasteSnippetLimit } from "../../lib/pasteSnippets";
import { themeOptions, useTheme, type AppTheme } from "../ThemeProvider";
import { SettingsPanel, SettingsSection } from "./settings-layout";
import { ToggleGroup, ToggleGroupItem } from "../ui/toggle-group";
import { Field, FieldContent, FieldDescription, FieldGroup, FieldLabel } from "../ui/field";
import { Input } from "../ui/input";

const themeDescriptions: Record<AppTheme, string> = {
  system: "Follow the browser or operating system preference.",
  prism: "The default high-contrast prism palette.",
  light: "A bright theme for daytime work.",
  dark: "A dim theme for low-light environments.",
};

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
      <SettingsPanel title="Appearance" description="Choose the interface color theme.">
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
                <span className="flex w-full flex-col items-start gap-1 py-2 text-left">
                  <span className="flex w-full items-center gap-2 font-medium">
                    <Icon data-icon="inline-start" aria-hidden="true" />
                    <span className="flex-1">{option.label}</span>
                    {selected && <CheckIcon aria-hidden="true" />}
                  </span>
                  <span className="text-xs font-normal whitespace-normal text-muted-foreground">
                    {themeDescriptions[option.value]}
                  </span>
                </span>
              </ToggleGroupItem>
            );
          })}
        </ToggleGroup>
      </SettingsPanel>
      <SettingsPanel title="Chat input" description="Browser preferences for the chat composer.">
        <FieldGroup>
          <Field>
            <FieldContent>
              <FieldLabel htmlFor="paste-snippet-limit">Paste snippet limit</FieldLabel>
              <FieldDescription>
                Text pasted into the chat input that is longer than this many characters becomes a snippet card.
                Default 100. Set 0 to turn it off. Stored in this browser.
              </FieldDescription>
            </FieldContent>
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
