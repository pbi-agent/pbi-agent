import { memo } from "react";
import { VisualSource } from "./AnswerFence";
import { DisplayFields, InteractionSurface } from "./InteractionSurface";
import { parseVisual } from "./visualSchema";

export default memo(function VisualBlock({ text }: { text: string }) {
  const form = parseVisual(text);
  if (!form) return <VisualSource text={text} />;
  return (
    <div className="my-4 min-w-0 animate-in duration-300 wrap-anywhere fade-in slide-in-from-bottom-1">
      {form.title ? <InteractionSurface form={form} /> : <>
        {form.description && <p className="mb-3 text-muted-foreground">{form.description}</p>}
        <DisplayFields form={form} />
      </>}
    </div>
  );
});
