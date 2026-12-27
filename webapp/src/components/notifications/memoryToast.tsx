import { msg } from "@/i18n";
import { toast } from "sonner";
import { useSettingsDialog } from "../../hooks/useSettingsDialog";
import type { WebEventOf } from "../../types";

type MemoryChangedEvent = WebEventOf<"memory_changed">;

const TITLES: Record<MemoryChangedEvent["payload"]["action"], string> = {
  get add() { return msg("other.memoryAdded"); },
  get update() { return msg("other.memoryUpdated"); },
  get delete() { return msg("other.memoryDeleted"); },
};

export function showMemoryToast({ payload }: MemoryChangedEvent): void {
  toast(TITLES[payload.action], {
    duration: 8000,
    description: <span className="line-clamp-3 wrap-anywhere">{payload.content}</span>,
    action: {
      label: msg("other.openMemory"),
      onClick: () => useSettingsDialog.getState().openMemory(),
    },
  });
}
