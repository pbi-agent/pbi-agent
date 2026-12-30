import { useTranslation } from "react-i18next";
import { interactiveMode, toolHistory } from "../../lib/sessionPreferences";
import { INTERACTIVE_SHORTCUT, TOOL_HISTORY_SHORTCUT } from "../session/sessionShortcuts";
import { useToolHistoryShortcut } from "../session/useSessionPreferences";
import { Kbd } from "../ui/kbd";
import { Switch } from "../ui/switch";
import { SettingsPanel } from "./settings-layout";

export function SessionPreferencesSection() {
  useToolHistoryShortcut();
  const { t } = useTranslation("ui");
  return (
    <>
      <PreferenceSwitch
        title={t("session.interactiveMode")}
        description={t("session.letTheAgentAnswerWithFormsCharts")}
        shortcut={INTERACTIVE_SHORTCUT}
        preference={interactiveMode}
      />
      <PreferenceSwitch
        title={t("session.toolHistory")}
        description={t("session.includeEarlierToolCallsAndResultsWhen")}
        shortcut={TOOL_HISTORY_SHORTCUT}
        preference={toolHistory}
      />
    </>
  );
}

function PreferenceSwitch({ title, description, shortcut, preference }: {
  title: string;
  description: string;
  shortcut: typeof TOOL_HISTORY_SHORTCUT;
  preference: typeof interactiveMode;
}) {
  const enabled = preference.useValue();
  return (
    <SettingsPanel
      title={title}
      description={description}
      actions={
        <>
          <Kbd>{shortcut.hint}</Kbd>
          <Switch aria-label={title} aria-keyshortcuts={shortcut.keys} checked={enabled} onCheckedChange={preference.set} />
        </>
      }
    />
  );
}
