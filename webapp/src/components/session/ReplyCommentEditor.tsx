import { useTranslation } from "react-i18next";
import { InputGroupTextarea } from "../ui/input-group";
import { Textarea } from "../ui/textarea";

export function ReplyCommentEditor({ comment, inline = false, onEdit, onBlur, onFinish }: {
  comment: string;
  inline?: boolean;
  onEdit: (comment: string) => void;
  onBlur?: () => void;
  onFinish?: () => void;
}) {
  const { t: msg } = useTranslation("ui");
  const Field = inline ? Textarea : InputGroupTextarea;
  return (
    <Field
      inline={inline}
      autoFocus={inline}
      rows={1}
      aria-label={msg("session.replyComment")}
      className={inline ? "max-h-28" : "max-h-40 min-h-9 min-w-0"}
      defaultValue={comment}
      onBlur={(event) => {
        const next = event.currentTarget.value.trim();
        if (next && next !== comment) onEdit(next);
        onBlur?.();
      }}
      onKeyDown={(event) => {
        const save = event.key === "Enter" && !event.shiftKey;
        if (event.nativeEvent.isComposing || (!save && event.key !== "Escape")) return;
        event.preventDefault();
        event.stopPropagation();
        if (!save) event.currentTarget.value = comment;
        event.currentTarget.blur();
        onFinish?.();
      }}
    />
  );
}
