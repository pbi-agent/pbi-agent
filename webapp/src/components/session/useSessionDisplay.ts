import { useMemo } from "react";
import {
  conversationId,
  projectMainTimelineItems,
  projectSubAgentTimelineItems,
  timelineItemSubAgentId,
  type TimelineProjection,
} from "../../sessionTimelineProjection";
import type { SessionRuntimeState } from "../../store";
import { type SubAgentState } from "../../store";
import type { ProcessingState, TimelineItem } from "../../types";

type SubAgentDisplayMap = Record<string, {
  title: string;
  status: string;
  intent?: string | null;
  turnElapsedSeconds?: number | null;
}>;

const EMPTY_TIMELINE_ITEMS: TimelineItem[] = [];

function useTimelineDisplayProjection(
  items: TimelineItem[],
  routeSubAgentId: string | null,
): { items: TimelineItem[]; itemsVersion: string } {
  const routeKey = routeSubAgentId ? `sub-agent:${routeSubAgentId}` : "main";
  const projection: TimelineProjection = useMemo(
    () => routeSubAgentId
      ? projectSubAgentTimelineItems(items, routeSubAgentId)
      : projectMainTimelineItems(items),
    [items, routeSubAgentId],
  );
  return {
    items: projection.items,
    itemsVersion: JSON.stringify([routeKey, projection.signature]),
  };
}

function useSubAgentDisplayMap(
  subAgents: Record<string, SubAgentState>,
  routeSubAgentId: string | null,
): SubAgentDisplayMap {
  return useMemo(() => {
    return Object.fromEntries(
      Object.entries(subAgents)
        .filter(([id]) => !routeSubAgentId || conversationId(id) === conversationId(routeSubAgentId))
        .map(([subAgentId, subAgent]) => [
        subAgentId,
        {
          title: subAgent.title,
          status: subAgent.status,
          intent: subAgent.intent ?? null,
          turnElapsedSeconds: subAgent.turnUsage?.elapsedSeconds ?? null,
        },
      ]),
    );
  }, [routeSubAgentId, subAgents]);
}

function useSubAgentItemMap(items: TimelineItem[]): Record<string, TimelineItem[]> {
  return useMemo(() => {
    const subAgentItems: Record<string, TimelineItem[]> = {};
    for (const item of items) {
      const subAgentId = timelineItemSubAgentId(item);
      if (!subAgentId) continue;
      subAgentItems[subAgentId] = [...(subAgentItems[subAgentId] ?? []), item];
    }
    return subAgentItems;
  }, [items]);
}

function showAgentActivity(agent: SubAgentState | null, latest?: TimelineItem): boolean {
  const hasFinalResponse = latest?.kind === "message" && latest.role === "assistant";
  return agent?.status === "running" && !hasFinalResponse;
}

export function useSessionDisplay(
  sessionState: SessionRuntimeState | null,
  routeSubAgentId: string | undefined,
) {
  const agentId = routeSubAgentId || null;
  const selectedCall = useMemo(() => {
    if (!agentId || !sessionState) return null;
    const selected = conversationId(agentId);
    return Object.entries(sessionState.subAgents).reverse()
      .find(([id]) => conversationId(id) === selected) ?? null;
  }, [agentId, sessionState]);
  const selectedSubAgent = selectedCall?.[1] ?? null;
  const runningSubAgentId = selectedSubAgent?.status === "running" ? selectedCall?.[0] : undefined;
  const rawTimelineItems = sessionState?.items ?? EMPTY_TIMELINE_ITEMS;
  const {
    items: displayedItems,
    itemsVersion: displayedItemsVersion,
  } = useTimelineDisplayProjection(
    rawTimelineItems,
    agentId,
  );
  const subAgentItems = useSubAgentItemMap(rawTimelineItems);
  const composerInputHistory = useMemo(
    () => {
      const history: string[] = [];
      for (const item of displayedItems) {
        if (
          item.kind === "message"
          && item.role === "user"
          && !item.subAgentId
        ) {
          const text = item.content.trimStart();
          if (!text || text.startsWith("<background_task_result ")) continue;
          history.push(item.content);
        }
      }
      return history;
    },
    [displayedItems],
  );
  const displayedSubAgents = useSubAgentDisplayMap(
    sessionState?.subAgents ?? {},
    agentId,
  );
  const displayState = agentId ? selectedSubAgent : sessionState;
  const activity = agentId && !showAgentActivity(selectedSubAgent, displayedItems.at(-1))
    ? null
    : displayState;
  const displayedProcessing: ProcessingState | null = activity?.processing ?? null;
  const displayedWaitMessage = activity?.waitMessage ?? null;

  return {
    selectedSubAgent, runningSubAgentId, displayedItems, displayedItemsVersion, subAgentItems, composerInputHistory,
    displayedSubAgents, displayedProcessing, displayedWaitMessage,
    ...displayUsage(displayState),
  };
}

function displayUsage(displayState: SessionRuntimeState | SubAgentState | null) {
  const turnUsage = displayState?.turnUsage;
  const displayedTurnElapsedSeconds = turnUsage?.elapsedSeconds ?? null;
  const displayedTurnCostUsd = turnUsage?.usage?.estimated_cost_usd ?? null;
  const displayedUsage = displayState?.sessionUsage ?? turnUsage?.usage ?? null;
  return { displayedTurnElapsedSeconds, displayedTurnCostUsd, displayedUsage };
}
