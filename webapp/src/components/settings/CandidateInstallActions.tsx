import { useRef, useState } from "react";
import { CheckIcon, DownloadIcon, RefreshCwIcon } from "lucide-react";
import { LoadingSpinner } from "../shared/LoadingSpinner";
import { Button } from "../ui/button";

/**
 * Returns `listing` with every candidate matching `isTarget` flagged as
 * installed, so the open Add dialog reflects an install without refetching.
 */
export function markCandidateInstalled<
  TListing extends { candidates: { installed: boolean }[] },
>(
  listing: TListing | null,
  isTarget: (candidate: TListing["candidates"][number]) => boolean,
): TListing | null {
  if (!listing) return listing;
  return {
    ...listing,
    candidates: listing.candidates.map((candidate) =>
      isTarget(candidate) ? { ...candidate, installed: true } : candidate,
    ),
  };
}

/**
 * Install controls for a candidate row in the Add Skill/Command/Agent dialogs.
 *
 * Not installed: a single Install button. Installed (the install target
 * already exists in the project): an Installed label plus a secondary Replace
 * action that overwrites the local copy after confirmation.
 */
export function CandidateInstallActions({
  kind,
  itemName,
  isInstalling,
  isInstalled,
  disabled,
  onInstall,
  onReplace,
}: {
  kind: "skill" | "command" | "agent";
  itemName: string;
  isInstalling: boolean;
  isInstalled: boolean;
  disabled: boolean;
  onInstall: () => void;
  onReplace: () => void;
}) {
  const trigger = useRef<HTMLButtonElement>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);

  if (!isInstalled) {
    return (
      <Button
        type="button"
        size="sm"
        variant="outline"
        onClick={onInstall}
        disabled={disabled}
        className="shrink-0"
      >
        {isInstalling ? (
          <LoadingSpinner size="sm" />
        ) : (
          <DownloadIcon data-icon="inline-start" />
        )}
        Install
      </Button>
    );
  }

  const question = `Replace ${kind} "${itemName}"?`;
  return (
    <div className="flex min-w-0 flex-col items-end gap-2">
      <div className="flex items-center gap-2">
        <span className="flex items-center gap-1 text-xs text-muted-foreground">
          <CheckIcon className="size-3" /> Installed
        </span>
        <Button ref={trigger} type="button" size="sm" variant="ghost" hidden={confirmOpen}
          className={confirmOpen ? "hidden" : undefined} onClick={() => setConfirmOpen(true)} disabled={disabled}>
          {isInstalling ? <LoadingSpinner size="sm" /> : <RefreshCwIcon data-icon="inline-start" />}
          Replace
        </Button>
      </div>
      {confirmOpen && (
        <div role="group" aria-label={question} className="max-w-xs space-y-2 text-sm wrap-anywhere">
          <p>{question} The installed {kind} will be overwritten. Local changes will be lost.</p>
          <div className="flex justify-end gap-2">
            <Button autoFocus type="button" size="sm" variant="outline" onClick={() => {
              setConfirmOpen(false);
              requestAnimationFrame(() => trigger.current?.focus());
            }}>Cancel</Button>
            <Button type="button" size="sm" variant="destructive" disabled={disabled} onClick={() => {
              setConfirmOpen(false);
              onReplace();
            }}>Replace</Button>
          </div>
        </div>
      )}
    </div>
  );
}
