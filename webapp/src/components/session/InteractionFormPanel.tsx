import { useTranslation } from "react-i18next";
import { useId, useRef, useState, type FormEvent } from "react";

import type { FormField, FormResponse, InteractionForm } from "../../api-types.generated";
import { InteractionLayout, type LayoutHandle } from "./InteractionLayout";
import { displayComponents } from "./InteractionSurface";
import { SESSION_COLUMN_CLASS, SESSION_GUTTER_CLASS } from "./SessionHeading";
import { Button } from "../ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "../ui/card";
import { Checkbox } from "../ui/checkbox";
import { Field, FieldContent, FieldDescription, FieldError, FieldLabel, FieldLegend, FieldSet } from "../ui/field";
import { Input } from "../ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../ui/select";
import { Switch } from "../ui/switch";
import { Textarea } from "../ui/textarea";

type Values = NonNullable<FormResponse["values"]>;
type Value = Values[string];

function initialValue(field: FormField): Value {
  if (field.default != null) return field.default;
  if (field.kind === "toggle") return false;
  if (field.kind === "multi" || (field.kind === "table" && field.selectable)) return [];
  return "";
}

type ControlProps = {
  field: FormField;
  value: Value;
  onChange: (value: Value) => void;
};

function MultiChoice({ field, label, value, onChange }: ControlProps & { label: string }) {
  const id = useId();
  const selected = Array.isArray(value) ? value : [];
  return (
    <FieldSet>
      <FieldLegend variant="label">{label}</FieldLegend>
      {field.options?.map((option, index) => (
        <Field key={option} orientation="horizontal">
          <Checkbox
            id={`${id}-${index}`}
            aria-describedby={field.descriptions ? `${id}-${index}-description` : undefined}
            checked={selected.includes(option)}
            onCheckedChange={(checked) => onChange(checked
              ? [...selected, option]
              : selected.filter((item) => item !== option))}
          />
          {field.descriptions ? (
            <FieldContent className="min-w-0">
              <FieldLabel htmlFor={`${id}-${index}`}>{option}</FieldLabel>
              <FieldDescription id={`${id}-${index}-description`}>{field.descriptions[index]}</FieldDescription>
            </FieldContent>
          ) : <FieldLabel htmlFor={`${id}-${index}`}>{option}</FieldLabel>}
        </Field>
      ))}
    </FieldSet>
  );
}

function FormControl({ field, value, onChange }: ControlProps) {
  const { t: msg } = useTranslation("ui");
  const id = useId();
  const label = field.required === false ? msg("session.optional", { value0: field.label }) : field.label;
  if (field.kind === "toggle") {
    return (
      <Field orientation="horizontal">
        <Switch id={id} checked={value === true} onCheckedChange={onChange} />
        <FieldLabel htmlFor={id}>{label}</FieldLabel>
      </Field>
    );
  }
  if (field.kind === "single" && (field.descriptions || field.recommended)) {
    const Cards = displayComponents.cards;
    const rows = field.options?.map((option, i) => [option, option, field.descriptions?.[i] ?? ""]);
    return <Cards field={{ ...field, kind: "cards", selectable: true, rows }} value={value} onChange={onChange} />;
  }
  if (field.kind === "multi") return <MultiChoice field={field} label={label} value={value} onChange={onChange} />;
  const input = {
    id,
    value: String(value),
    required: field.required !== false,
    autoComplete: "off",
    maxLength: 4000,
  };
  return (
    <Field>
      <FieldLabel htmlFor={id}>{label}</FieldLabel>
      {field.kind === "single" ? (
        <div className="flex items-center gap-2">
          <Select value={String(value)} onValueChange={onChange}>
            <SelectTrigger id={id} className="min-w-0 flex-1">
              <SelectValue placeholder={msg("session.chooseAnOption")} />
            </SelectTrigger>
            <SelectContent>
              {field.options?.map((option) => <SelectItem key={option} value={option}>{option}</SelectItem>)}
            </SelectContent>
          </Select>
          {!input.required && value && <Button type="button" variant="ghost" onClick={() => onChange("")}>{msg("common.clear")}</Button>}
        </div>
      ) : field.kind === "textarea" ? (
        <Textarea {...input} onChange={(event) => onChange(event.target.value)} />
      ) : (
        <>
          <Input {...input} type={field.kind} step={field.kind === "number" ? "any" : undefined}
            list={field.options ? `${id}-choices` : undefined} onChange={(event) => onChange(event.target.value)} />
          {field.options && <datalist id={`${id}-choices`}>
            {field.options.map((option) => <option key={option} value={option} />)}
          </datalist>}
        </>
      )}
    </Field>
  );
}

const components = {
  single: FormControl, multi: FormControl, toggle: FormControl,
  text: FormControl, textarea: FormControl, number: FormControl,
  ...displayComponents,
} satisfies Record<FormField["kind"], React.ComponentType<ControlProps>>;

function InteractionControl(props: ControlProps) {
  const Component = components[props.field.kind];
  return <Component {...props} />;
}

export function InteractionFormPanel({ form, isSubmitting, errorMessage, onRespond }: {
  form: InteractionForm;
  isSubmitting: boolean;
  errorMessage?: string;
  onRespond: (response: FormResponse) => void;
}) {
  const { t: msg } = useTranslation("ui");
  const [draft, setDraft] = useState<Values>(() => Object.fromEntries(
    form.fields.map((field) => [field.id, initialValue(field)]),
  ));
  const layout = useRef<LayoutHandle>(null);
  const [error, setError] = useState("");
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSubmitting) return;
    const values: Values = {};
    for (const field of form.fields) {
      if (field.kind in displayComponents && !field.selectable) continue;
      const value = draft[field.id];
      if ((typeof value === "string" && !value.trim()) || (Array.isArray(value) && !value.length)) {
        if (field.required === false) continue;
        layout.current?.reveal(field);
        setError(msg("session.isRequired", { value0: field.label }));
        return;
      }
      if (field.kind === "number" && (!Number.isFinite(Number(value)) || Math.abs(Number(value)) > Number.MAX_SAFE_INTEGER)) {
        layout.current?.reveal(field);
        setError(msg("session.enterAValidNumberFor", { value0: field.label }));
        return;
      }
      values[field.id] = field.kind === "number" ? Number(value) : value;
    }
    onRespond({ status: "submitted", values });
  };
  return (
    <form noValidate={!!form.fields[0]?.group} aria-label={msg("session.assistantForm")} autoComplete="off" onSubmit={submit} className={`flex max-h-3/5 shrink-0 animate-in flex-col pb-2 fade-in slide-in-from-bottom-2 ${SESSION_GUTTER_CLASS}`} data-user-questions-panel>
      <div className={`flex min-h-0 flex-col ${SESSION_COLUMN_CLASS}`}>
        <Card className="min-h-0 wrap-anywhere">
          <div className="min-h-0 overflow-y-auto">
            <CardHeader className="mb-5">
              <CardTitle>{form.title}</CardTitle>
              {form.description && <CardDescription>{form.description}</CardDescription>}
              <CardDescription>{msg("session.answersGoToTheAssistantDonT")}</CardDescription>
            </CardHeader>
            <CardContent>
              <InteractionLayout form={form} ref={layout}>
                {(field) => (
                  <InteractionControl key={field.id} field={field} value={draft[field.id]} onChange={(next) => {
                    setError("");
                    setDraft((current) => ({ ...current, [field.id]: next }));
                  }} />
                )}
              </InteractionLayout>
            </CardContent>
          </div>
          <CardFooter>
            <div className="flex w-full flex-wrap items-center justify-end gap-2">
              <FieldError className="mr-auto">{error || errorMessage}</FieldError>
              <Button type="button" variant="outline" disabled={isSubmitting} onClick={() => onRespond({ status: "cancelled" })}>{msg("common.cancel")}</Button>
              <Button type="submit" disabled={isSubmitting}>{msg("session.continue")}</Button>
            </div>
          </CardFooter>
        </Card>
      </div>
    </form>
  );
}
