import {
  AppWindowIcon, CopyIcon, ListIcon, PencilIcon, PinIcon, PinOffIcon, PrinterIcon, SearchIcon, SplitIcon, Trash2Icon,
} from "lucide-react";
import { useRef, useState, type FormEvent, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";
import { fetchSessionDetail } from "../../api";
import { useIsMobile } from "../../hooks/use-mobile";
import type { SessionRecord } from "../../types";
import { writeClipboardText } from "../shared/CopyShortcut";
import {
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuPortal,
  DropdownMenuSeparator,
  DropdownMenuSub,
  DropdownMenuSubContent,
  DropdownMenuSubTrigger,
} from "../ui/dropdown-menu";
import { Field, FieldLabel } from "../ui/field";
import { FormDialog } from "../ui/form-dialog";
import { Input } from "../ui/input";
import { DeleteSessionModal } from "./DeleteSessionModal";
import { promptPreview, type TranscriptControl } from "./TimelineNavigation";
import { mapHistoryItem } from "./sessionHistoryMerge";
import { sessionMarkdown } from "./sessionMarkdown";
import { createTurnBuilder, type TimelineTurn } from "./timelineTurns";
import { buildRenderUnits, visibleTranscriptItems } from "./timelineUnits";
import { useSessionRecordActions } from "./useSessionRecordActions";

function RenameDialog({ session, rename, onClose }: {
  session: SessionRecord;
  rename: ReturnType<typeof useSessionRecordActions>["rename"];
  onClose: () => void;
}) {
  const { t: msg } = useTranslation("ui");
  const [title, setTitle] = useState(session.title);
  const next = title.trim();
  const unchanged = !next || next === session.title;
  function submit(event: FormEvent) {
    event.preventDefault();
    if (!unchanged) rename.mutate({ session, title: next }, { onSuccess: onClose });
  }
  return (
    <FormDialog
      open
      onOpenChange={(open) => {
        if (!open && !rename.isPending) onClose();
      }}
      title={msg("session.renameSession")}
      size="sm"
      onSubmit={submit}
      onCancel={onClose}
      isPending={rename.isPending}
      error={rename.error?.message}
      primaryAction={{ label: msg("session.save"), pendingLabel: msg("common.saving"), disabled: unchanged }}
    >
      <Field>
        <FieldLabel htmlFor="rename-session-title">{msg("session.sessionTitle")}</FieldLabel>
        <Input
          id="rename-session-title"
          value={title}
          placeholder={msg("session.untitledSession")}
          autoFocus
          onFocus={(event) => event.target.select()}
          onChange={(event) => setTitle(event.target.value)}
        />
      </Field>
    </FormDialog>
  );
}

async function savedTurns(session: SessionRecord): Promise<TimelineTurn[]> {
  const { history_items } = await fetchSessionDetail(session.session_id, "global");
  const items = visibleTranscriptItems(history_items.map(mapHistoryItem));
  return createTurnBuilder()(buildRenderUnits(items, { showSubAgentCards: true }), false);
}

/** What the session menus do, and the dialogs they open. Render `dialogs` outside of the menu. */
export function useSessionMenuActions() {
  const { t: msg } = useTranslation("ui");
  const { pin, rename, remove, fork } = useSessionRecordActions();
  const [dialog, setDialog] = useState<{ kind: "rename" | "delete"; session: SessionRecord } | null>(null);
  const close = () => setDialog(null);

  /** Without the turns on screen, it copies what is saved. */
  async function copy(session: SessionRecord, turns?: readonly TimelineTurn[]) {
    try {
      const title = session.title || msg("session.untitledSession");
      await writeClipboardText(turns
        ? sessionMarkdown(title, turns)
        : savedTurns(session).then((saved) => sessionMarkdown(title, saved)));
      toast.success(msg("session.copiedAsMarkdown"));
    } catch {
      toast.error(msg("common.copyFailed"));
    }
  }

  let dialogs: ReactNode = null;
  if (dialog?.kind === "rename") {
    dialogs = <RenameDialog session={dialog.session} rename={rename} onClose={close} />;
  } else if (dialog) {
    const { session } = dialog;
    dialogs = (
      <DeleteSessionModal
        session={session}
        isDeleting={remove.isPending}
        error={remove.error?.message ?? null}
        onConfirm={(discardFiles) => remove.mutate({ session, discardFiles }, { onSuccess: close })}
        onClose={close}
      />
    );
  }
  return {
    pin: pin.mutate,
    /** One at a time: a second click must not make a second copy. */
    fork: (session: SessionRecord) => {
      if (!fork.isPending) fork.mutate(session);
    },
    copy,
    rename: (session: SessionRecord) => {
      rename.reset();
      setDialog({ kind: "rename", session });
    },
    remove: (session: SessionRecord) => {
      remove.reset();
      setDialog({ kind: "delete", session });
    },
    dialogs,
  };
}

function openInNewWindow(path: string) {
  const { outerWidth: width, outerHeight: height } = window;
  window.open(path, "_blank", `popup,noopener,width=${width},height=${height}`);
}

/** On a phone there is no room beside the menu (`w-60`, `p-3`), so the outline covers it up to its right edge. */
const COVER_MENU = -228;

/** The prompts of the session. Choosing one goes there. */
function OutlineMenu({ turns, onJump }: { turns: readonly TimelineTurn[]; onJump: (key: string) => void }) {
  const { t: msg } = useTranslation("ui");
  const mobile = useIsMobile();
  return (
    <DropdownMenuSub>
      <DropdownMenuSubTrigger
        disabled={!turns.some((turn) => turn.prompt)}
        // The outline opens right under the pointer there, which must not count as leaving for another item.
        onPointerLeave={mobile ? (event) => event.preventDefault() : undefined}
      >
        <ListIcon aria-hidden="true" />{msg("session.conversationOutline")}
      </DropdownMenuSubTrigger>
      <DropdownMenuPortal>
        <DropdownMenuSubContent
          sideOffset={mobile ? COVER_MENU : undefined}
          className="max-h-(--radix-dropdown-menu-content-available-height) w-72 overflow-y-auto"
        >
          {turns.map(({ key, prompt }) => prompt ? (
            <DropdownMenuItem key={key} onSelect={() => onJump(key)}>
              <span className="truncate">{promptPreview(prompt)}</span>
            </DropdownMenuItem>
          ) : null)}
        </DropdownMenuSubContent>
      </DropdownMenuPortal>
    </DropdownMenuSub>
  );
}

/** The conversation on screen, for what only works there. */
export type OpenTranscript = {
  /** As they were when the menu opened. */
  turns: readonly TimelineTurn[];
  /** As they are now: an answer can go on while the menu is open. */
  currentTurns: () => readonly TimelineTurn[];
  jump: TranscriptControl["jump"];
  find: () => void;
  print: () => void;
};

/** The menu of a session, the same in the session list and in the open chat. */
export function SessionMenuContent({ session, actions, path, label, transcript, part = false }: {
  session: SessionRecord;
  actions: ReturnType<typeof useSessionMenuActions>;
  /** Where a new window goes. Null when it cannot show the session. */
  path: string | null;
  label?: ReactNode;
  transcript?: OpenTranscript;
  /** An agent's conversation is part of a session, so it has no name or pin of its own. */
  part?: boolean;
}) {
  const { t: msg } = useTranslation("ui");
  const empty = transcript ? !transcript.turns.length : false;
  // What takes the focus keeps it: the menu must not give it back to its button.
  const afterClose = useRef<(() => void) | null>(null);
  function later(action: () => void) {
    afterClose.current = action;
  }
  function openDialog(open: (session: SessionRecord) => void) {
    later(() => undefined);
    open(session);
  }
  return (
    <DropdownMenuContent
      align="end"
      className="w-60"
      onCloseAutoFocus={(event) => {
        const action = afterClose.current;
        if (!action) return;
        afterClose.current = null;
        event.preventDefault();
        action();
      }}
    >
      {label}
      {path ? (
        <>
          <DropdownMenuItem onSelect={() => openInNewWindow(path)}>
            <AppWindowIcon aria-hidden="true" />{msg("session.openInNewWindow")}
          </DropdownMenuItem>
          <DropdownMenuSeparator />
        </>
      ) : null}
      {part ? null : (
        <>
          <DropdownMenuItem onSelect={() => actions.pin(session)}>
            {session.pinned ? <PinOffIcon aria-hidden="true" /> : <PinIcon aria-hidden="true" />}
            {session.pinned ? msg("session.unpin") : msg("session.pin")}
          </DropdownMenuItem>
          <DropdownMenuItem onSelect={() => openDialog(actions.rename)}>
            <PencilIcon aria-hidden="true" />{msg("session.rename")}
          </DropdownMenuItem>
          <DropdownMenuItem disabled={empty} onSelect={() => actions.fork(session)}>
            <SplitIcon aria-hidden="true" />{msg("session.fork")}
          </DropdownMenuItem>
        </>
      )}
      {transcript ? (
        <>
          <OutlineMenu turns={transcript.turns} onJump={transcript.jump} />
          <DropdownMenuItem disabled={empty} onSelect={() => later(transcript.find)}>
            <SearchIcon aria-hidden="true" />{msg("session.findInChat")}
          </DropdownMenuItem>
        </>
      ) : null}
      <DropdownMenuItem disabled={empty} onSelect={() => void actions.copy(session, transcript?.currentTurns())}>
        <CopyIcon aria-hidden="true" />{msg("session.copyAsMarkdown")}
      </DropdownMenuItem>
      {transcript ? (
        <DropdownMenuItem disabled={empty} onSelect={() => later(transcript.print)}>
          <PrinterIcon aria-hidden="true" />{msg("session.print")}
        </DropdownMenuItem>
      ) : null}
      {part ? null : (
        <>
          <DropdownMenuSeparator />
          <DropdownMenuItem variant="destructive" onSelect={() => openDialog(actions.remove)}>
            <Trash2Icon aria-hidden="true" />{msg("common.delete")}
          </DropdownMenuItem>
        </>
      )}
    </DropdownMenuContent>
  );
}
