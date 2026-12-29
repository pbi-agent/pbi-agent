import { useTranslation } from "react-i18next";
import { setInteractiveMode, useInteractiveMode } from "../../lib/interactiveMode";
import { INTERACTIVE_SHORTCUT } from "../session/sessionShortcuts";
import { Kbd } from "../ui/kbd";
import { Switch } from "../ui/switch";
import { SettingsPanel } from "./settings-layout";

export function InteractiveModeSection() {
  const { t } = useTranslation("ui");
  const enabled = useInteractiveMode();
  const title = t("session.interactiveMode");
  return (
    <SettingsPanel
      title={title}
      description={t("session.letTheAgentAnswerWithFormsCharts")}
      actions={
        <>
          <Kbd>{INTERACTIVE_SHORTCUT.hint}</Kbd>
          <Switch aria-label={title} checked={enabled} onCheckedChange={setInteractiveMode} />
        </>
      }
    />
  );
}
