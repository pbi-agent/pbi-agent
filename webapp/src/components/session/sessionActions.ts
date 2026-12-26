import { createContext } from "react";

export type ReplyOptions = {
  /** What the comment points at, when that is not the element that gets the focus back. */
  anchor?: HTMLElement;
  onClose?: () => void;
};

export const SessionActionsContext = createContext<{
  suggest: (text: string) => void;
  /** Opens a comment on a quote. `trigger` gets the focus back. */
  reply: (quote: string, trigger: HTMLElement, options?: ReplyOptions) => void;
} | null>(null);
