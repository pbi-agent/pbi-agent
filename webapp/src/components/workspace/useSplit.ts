import type { RefObject } from "react";
import { usePanelPreferences } from "./panelPreferences";
import { useElementWidth } from "./useElementWidth";

/** Both versions fit next to each other from here on. */
const ROOM_FOR_TWO = 880;
/** Below this, two columns are too narrow to read. */
const MIN_WIDTH = 520;

/**
 * Whether both versions show side by side: as the user chose, or else as soon as
 * there is room. The scroller has to keep the space of its scrollbar free
 * (`scrollbar-stable`), or a layout that needs one takes away its own room.
 */
export function useSplit(ref: RefObject<Element | null>, changed: boolean) {
  const width = useElementWidth(ref);
  const chosen = usePanelPreferences((state) => state.split);
  const setPreferences = usePanelPreferences((state) => state.set);
  const canSplit = changed && (width === 0 || width >= MIN_WIDTH);
  const split = canSplit && (chosen ?? width >= ROOM_FOR_TWO);
  return {
    canSplit,
    split,
    toggleSplit: () => {
      if (canSplit) setPreferences({ split: !split });
    },
  };
}
