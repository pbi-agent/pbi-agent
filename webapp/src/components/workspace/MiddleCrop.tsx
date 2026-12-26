const TAIL = 7;
/** Shorter names lose more to the dots than they would keep. */
const LONG = 14;

/** A name that is cropped in its middle, because branches often differ only at the end. */
export function MiddleCrop({ text }: { text: string }) {
  if (text.length < LONG) return <span className="min-w-6 truncate">{text}</span>;
  return (
    <span data-middle-crop="" className="flex min-w-6 overflow-hidden">
      <span className="truncate">{text.slice(0, -TAIL)}</span>
      <span className="shrink-0">{text.slice(-TAIL)}</span>
    </span>
  );
}
