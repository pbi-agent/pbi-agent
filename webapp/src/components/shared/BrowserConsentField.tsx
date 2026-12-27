import { useTranslation } from "react-i18next";
import { useId } from "react";
import { Field, FieldLabel } from "../ui/field";
import { Switch } from "../ui/switch";

export function BrowserConsentField({ checked, onChange }: { checked: boolean; onChange: (value: boolean) => void }) {
  const { t: msg } = useTranslation("ui");
  const id = useId();
  return (
    <Field orientation="horizontal">
      <FieldLabel htmlFor={id} className="flex-1">
        {msg("other.allowThisTaskToControlChromeIncluding")}
      </FieldLabel>
      <Switch id={id} checked={checked} onCheckedChange={onChange} />
    </Field>
  );
}
