import { memo } from "react";
import { VisualSource } from "./AnswerFence";
import { DisplayFields, InteractionSurface } from "./InteractionSurface";
import { parseVisual } from "./visualSchema";

export default memo(function VisualBlock({ text }: { text: string }) {
  const form = parseVisual(text);
  if (!form) return <VisualSource text={text} invalid />;
  return (
    <div className="my-3 min-w-0 wrap-anywhere">
      {form.title ? <InteractionSurface form={form} /> : <>
        {form.description && <p className="mb-2 text-muted-foreground">{form.description}</p>}
        <DisplayFields form={form} />
      </>}
      <VisualSource text={text} />
    </div>
  );
});
