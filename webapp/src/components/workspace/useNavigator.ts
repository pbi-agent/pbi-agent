import { useContext, useState } from "react";
import { COLUMNS_WIDTH, PanelWidth, ROOMY_WIDTH } from "./PanelSplit";
import { usePanelPreferences } from "./panelPreferences";

/**
 * Whether the list next to the page shows. With room for both it stays as the
 * user left it. In a narrow panel it takes the place of the page until something is picked.
 */
export function useNavigator({ start, empty, remember = false }: {
  /** `roomy` shows the list only when there is plenty of space. */
  start: boolean | "roomy";
  /** There is no page to show yet. */
  empty: boolean;
  /** Keep the choice for the next time. */
  remember?: boolean;
}) {
  const width = useContext(PanelWidth);
  const narrow = width > 0 && width < COLUMNS_WIDTH;
  const [chosen, setChosen] = useState<boolean | null>(start === "roomy" ? null : start);
  const [over, setOver] = useState(false);
  const setPreferences = usePanelPreferences((state) => state.set);
  const beside = chosen ?? width >= ROOMY_WIDTH;
  return {
    open: narrow ? empty || over : beside,
    covering: narrow,
    toggle: () => {
      if (narrow) {
        setOver(!over);
        return;
      }
      setChosen(!beside);
      if (remember) setPreferences({ explorerOpen: !beside });
    },
    /** Something was picked from the list. */
    picked: () => setOver(false),
  };
}
