import { useId } from "react";
import { Field, FieldLabel } from "../ui/field";
import { Switch } from "../ui/switch";

export function BrowserConsentField({ checked, onChange }: { checked: boolean; onChange: (value: boolean) => void }) {
  const id = useId();
  return (
    <Field orientation="horizontal">
      <FieldLabel htmlFor={id} className="flex-1">
        Allow this task to control Chrome, including signed-in pages, on every run
      </FieldLabel>
      <Switch id={id} checked={checked} onCheckedChange={onChange} />
    </Field>
  );
}
