import { useMemo } from "react";
import {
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
    if (routeSubAgentId) {
      const selected = subAgents[routeSubAgentId] ?? {
        title: routeSubAgentId,
        status: "completed",
      };
      return {
        [routeSubAgentId]: {
          title: selected.title,
          status: selected.status,
          intent: selected.intent ?? null,
          turnElapsedSeconds: selected.turnUsage?.elapsedSeconds ?? null,
        },
      };
    }
    return Object.fromEntries(
      Object.entries(subAgents).map(([subAgentId, subAgent]) => [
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

export function useSessionDisplay(
  sessionState: SessionRuntimeState | null,
  routeSubAgentId: string | undefined,
) {
  const isSubAgentRoute = Boolean(routeSubAgentId);
  const selectedSubAgent = isSubAgentRoute && routeSubAgentId
    ? sessionState?.subAgents[routeSubAgentId] ?? null
    : null;
  const selectedSubAgentIsRunning = selectedSubAgent?.status === "running";
  const rawTimelineItems = sessionState?.items ?? EMPTY_TIMELINE_ITEMS;
  const {
    items: displayedItems,
    itemsVersion: displayedItemsVersion,
  } = useTimelineDisplayProjection(
    rawTimelineItems,
    isSubAgentRoute ? routeSubAgentId ?? null : null,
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
          && item.content.trim().length > 0
        ) {
          history.push(item.content);
        }
      }
      return history;
    },
    [displayedItems],
  );
  const displayedSubAgents = useSubAgentDisplayMap(
    sessionState?.subAgents ?? {},
    isSubAgentRoute ? routeSubAgentId ?? null : null,
  );
  const latestDisplayedItem = displayedItems.at(-1);
  const selectedSubAgentHasFinalResponse =
    latestDisplayedItem?.kind === "message" && latestDisplayedItem.role === "assistant";
  const showSelectedSubAgentProcessing =
    selectedSubAgentIsRunning && !selectedSubAgentHasFinalResponse;
  const displayedProcessing: ProcessingState | null = isSubAgentRoute
    ? showSelectedSubAgentProcessing
      ? selectedSubAgent?.processing ?? null
      : null
    : sessionState?.processing ?? null;
  const displayedWaitMessage = isSubAgentRoute
    ? showSelectedSubAgentProcessing
      ? selectedSubAgent?.waitMessage ?? null
      : null
    : sessionState?.waitMessage ?? null;
  const displayedTurnElapsedSeconds = isSubAgentRoute
    ? selectedSubAgent?.turnUsage?.elapsedSeconds ?? null
    : sessionState?.turnUsage?.elapsedSeconds ?? null;
  const displayedTurnCostUsd = isSubAgentRoute
    ? selectedSubAgent?.turnUsage?.usage?.estimated_cost_usd ?? null
    : sessionState?.turnUsage?.usage?.estimated_cost_usd ?? null;
  const displayedUsage = isSubAgentRoute
    ? selectedSubAgent?.sessionUsage ?? selectedSubAgent?.turnUsage?.usage ?? null
    : sessionState?.sessionUsage ?? sessionState?.turnUsage?.usage ?? null;

  return {
    selectedSubAgent, displayedItems, displayedItemsVersion, subAgentItems, composerInputHistory,
    displayedSubAgents, displayedProcessing, displayedWaitMessage, displayedTurnElapsedSeconds,
    displayedTurnCostUsd, displayedUsage,
  };
}
