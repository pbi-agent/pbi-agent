import { useTranslation } from "react-i18next";
import type { CSSProperties } from "react";
import type { Stop } from "./useStops";

/** Where the changes are in the whole file, drawn along its right edge. Click one to go there. */
export function ChangeRail({ stops, current, onJump }: {
  stops: readonly Stop[];
  current: number;
  onJump: (index: number) => void;
}) {
  const { t: msg } = useTranslation("ui");
  if (!stops.length) return null;
  return (
    <div data-slot="change-rail" role="group" aria-label={msg("workspace.changesInThisFile")}>
      {stops.map(({ top, size, tone, label }, index) => (
        <button
          key={index}
          type="button"
          // The keys J and K do the same without a tab stop per change.
          tabIndex={-1}
          data-tone={tone}
          aria-label={label}
          aria-current={index === current || undefined}
          title={label}
          style={{ "--top": top, "--size": size } as CSSProperties}
          onClick={() => onJump(index)}
        />
      ))}
    </div>
  );
}
