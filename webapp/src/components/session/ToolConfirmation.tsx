import { useTranslation } from "react-i18next";
import { ShieldQuestionIcon } from "lucide-react";
import { useId } from "react";
import type { FormResponse, InteractionForm } from "../../api-types.generated";
import { Button } from "../ui/button";
import { FieldError } from "../ui/field";
import { Item, ItemActions, ItemContent, ItemDescription, ItemMedia, ItemTitle } from "../ui/item";
import { SESSION_COLUMN_CLASS, SESSION_GUTTER_CLASS } from "./SessionHeading";

export function isToolConfirmation(promptId: string, form: InteractionForm) {
  const [field] = form.fields;
  return promptId.startsWith("permission-") && form.fields.length === 1
    && field.id === "access" && field.kind === "single"
    && field.options?.includes("Block") && field.options.includes("Allow");
}

export function ToolConfirmation({ form, isSubmitting, errorMessage, onRespond }: {
  form: InteractionForm;
  isSubmitting: boolean;
  errorMessage?: string;
  onRespond: (response: FormResponse) => void;
}) {
  const { t: msg } = useTranslation("ui");
  const id = useId();
  const respond = (access: "Block" | "Allow") => onRespond({ status: "submitted", values: { access } });
  return (
    <div data-user-questions-panel className={`max-h-3/5 shrink-0 overflow-y-auto pb-2 ${SESSION_GUTTER_CLASS}`}>
      <div className={SESSION_COLUMN_CLASS}>
        <Item variant="outline" size="sm" role="group" aria-labelledby={id} aria-describedby={`${id}-scope`}>
          <ItemMedia variant="icon"><ShieldQuestionIcon aria-hidden /></ItemMedia>
          <ItemContent className="min-w-0 wrap-anywhere">
            <ItemTitle id={id} wrap>{form.title}</ItemTitle>
            <ItemDescription id={`${id}-scope`} wrap>{form.fields[0].label}</ItemDescription>
            {errorMessage && <FieldError role="alert">{errorMessage}</FieldError>}
          </ItemContent>
          <ItemActions className="basis-full justify-end @xl/chat:basis-auto">
            <Button size="sm" variant="outline" disabled={isSubmitting} onClick={() => respond("Block")}>{msg("session.deny")}</Button>
            <Button size="sm" disabled={isSubmitting} onClick={() => respond("Allow")}>{msg("session.approve")}</Button>
          </ItemActions>
        </Item>
      </div>
    </div>
  );
}
