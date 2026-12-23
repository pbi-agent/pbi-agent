import { createContext } from "react";

export const SessionActionsContext = createContext<{
  suggest: (text: string) => void;
  reply: (quote: string, trigger: HTMLElement) => void;
} | null>(null);
