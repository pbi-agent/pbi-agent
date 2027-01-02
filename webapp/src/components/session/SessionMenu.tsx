import { EllipsisVerticalIcon } from "lucide-react";
import { useState, type ComponentProps, type RefObject } from "react";
import { useTranslation } from "react-i18next";
import type { SessionRecord } from "../../types";
import { Button } from "../ui/button";
import { DropdownMenu, DropdownMenuLabel, DropdownMenuTrigger } from "../ui/dropdown-menu";
import { WorkspaceToggle } from "../workspace/WorkspaceToggle";
import { SessionMenuContent, useSessionMenuActions } from "./SessionActionsMenu";
import type { TranscriptControl } from "./TimelineNavigation";
import type { TimelineTurn } from "./timelineTurns";
import { usePrintLayout } from "./usePrintLayout";

type SessionMenuProps = {
  session: SessionRecord;
  subAgent: boolean;
  transcriptRef: RefObject<TranscriptControl | null>;
  focusComposer: () => void;
};

function SessionMenu({ session, subAgent, transcriptRef, focusComposer }: SessionMenuProps) {
  const { t: msg } = useTranslation("ui");
  const actions = useSessionMenuActions();
  const [turns, setTurns] = useState<readonly TimelineTurn[]>([]);
  const title = session.title || msg("session.untitledSession");
  usePrintLayout(title);
  return (
    <>
      <DropdownMenu onOpenChange={(open) => {
        if (open) setTurns(transcriptRef.current?.turns ?? []);
      }}>
        <DropdownMenuTrigger asChild>
          <Button type="button" variant="ghost" size="icon-sm" className="group/nav size-10" aria-label={msg("session.sessionActions")}>
            <EllipsisVerticalIcon aria-hidden="true" className="size-5 opacity-80 transition-opacity group-hover/nav:opacity-100" />
          </Button>
        </DropdownMenuTrigger>
        <SessionMenuContent
          session={session}
          actions={actions}
          path={window.location.pathname}
          part={subAgent}
          label={<DropdownMenuLabel><span className="line-clamp-2 wrap-anywhere">{title}</span></DropdownMenuLabel>}
          transcript={{
            turns,
            currentTurns: () => transcriptRef.current?.turns ?? turns,
            jump: (key) => transcriptRef.current?.jump(key),
            find: () => transcriptRef.current?.find(focusComposer),
            print: () => window.print(),
          }}
        />
      </DropdownMenu>
      {actions.dialogs}
    </>
  );
}

/** The corner of the chat: the workspace panel, while it is closed, and what can be done with the session. */
export function SessionControls({ session, panel, ...menu }: Omit<SessionMenuProps, "session"> & {
  /** Null until the session is saved and loaded. */
  session: SessionRecord | null;
  panel: ComponentProps<typeof WorkspaceToggle>;
}) {
  return (
    <div className="absolute top-1 right-1 z-20 flex">
      <WorkspaceToggle {...panel} />
      {session ? <SessionMenu key={session.session_id} session={session} {...menu} /> : null}
    </div>
  );
}
