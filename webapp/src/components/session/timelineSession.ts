import { createContext } from "react";
import type { SubAgentSummary, WorkItem } from "./timelineUnits";

/** What the rows deep inside a turn need to know about the session around them. */
export type TimelineSessionValue = {
  parentSessionId?: string;
  targetRunId?: string;
  subAgents: Record<string, SubAgentSummary>;
  showSubAgentCards: boolean;
  onForkMessage?: (messageId: string) => void;
  interruptingShellCallId?: string | null;
  onInterruptShellTool?: (callId: string) => void;
};

export const TimelineSession = createContext<TimelineSessionValue>({ subAgents: {}, showSubAgentCards: true });

/** Own work of each agent. Kept apart because it changes with every item of the session. */
export const SubAgentItems = createContext<Record<string, WorkItem[]>>({});
