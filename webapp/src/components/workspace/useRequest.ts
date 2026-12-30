import { msg } from "@/i18n";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { fetchGitRequest, finishDraft, getCommits, mergeRequest, openRequest, switchBranch, writeRequestText } from "../../api";
import type { GitHistory, GitRequest, GitRequestState } from "../../types";
import type { CommitActions, ResultPage } from "./useCommitActions";
import { REQUEST } from "./useGitWork";

/** How often the server is asked while the changes are on screen. */
const REFRESH_MS = 60_000;
/** The same while checks run, or while the server works out whether it can merge. */
const WAITING_REFRESH_MS = 15_000;

export type MergeMethod = GitRequest["methods"][number];

function isWaiting(request: GitRequest | null | undefined, hasRequestLink: boolean): boolean {
  // Creation may return a URL before GitHub lists the request for this branch.
  if (!request) return hasRequestLink;
  return request.blocker === "unknown" || request.blocker === "checks_running" || request.checks.some((check) => check.state === "running");
}

function canCreateRequest(data: GitRequestState, sync: GitHistory["sync"] | undefined, hasRequestLink: boolean) {
  if (!data.available || data.request || hasRequestLink) return false;
  return Boolean(sync?.main_ahead && !sync.ahead && !sync.behind);
}

/** GitHub can allow merging before CI finishes. Keep the guided workflow on checks. */
function waitForChecks(request: GitRequest | null): GitRequest | null {
  if (!request || request.state !== "open" || request.blocker) return request;
  if (request.checks.some((check) => check.state === "running")) return { ...request, blocker: "checks_running" };
  if (request.checks.some((check) => check.state === "failed")) return { ...request, blocker: "checks_failed" };
  return request;
}

/** Title and description of a request that is not open yet. */
function useRequestForm(folder: string | null, sessionId: string | null, version: string) {
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState<{ title?: string; body?: string }>({});
  const [draft, setDraft] = useState(false);
  const { data, isFetching, error } = useQuery({
    queryKey: ["request-text", folder, sessionId, version],
    queryFn: () => writeRequestText(folder, sessionId),
    enabled: open,
    staleTime: Infinity,
    retry: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });
  const [title = "", ...rest] = (data ?? "").split("\n");
  return {
    open,
    setOpen,
    title: typed.title ?? title,
    body: typed.body ?? rest.join("\n").trim(),
    type: (next: { title?: string; body?: string }) => setTyped((current) => ({ ...current, ...next })),
    draft,
    setDraft,
    writing: isFetching,
    error: error?.message ?? null,
    reset: () => {
      setOpen(false);
      setTyped({});
      setDraft(false);
    },
  };
}

type RequestSource = {
  folder: string | null;
  history: GitHistory | undefined;
  actions: CommitActions;
};

const requestPage = (link: string | null | undefined): ResultPage | null => (link ? { link, kind: "request" } : null);

/** What the pull request is about to become, each as one git action. */
function requestActions({ folder, history, actions }: RequestSource, form: ReturnType<typeof useRequestForm>, request: GitRequest | null) {
  const { act, say } = actions;
  return {
    submit: () => {
      if (!form.title.trim()) return;
      const { title, body, draft } = form;
      return act(() => openRequest(folder, { title, body, draft }), ({ link }) => {
        form.reset();
        say(draft ? msg("workspace.openedADraft") : msg("workspace.openedThePullRequest"), requestPage(link));
      }, msg("workspace.openingThePullRequest"));
    },
    merge: ({ method, deleteBranch, setAsking }: ReturnType<typeof useMerging>) => {
      if (!request) return;
      const { number, head, link } = request;
      return act(() => mergeRequest(folder, { number, method, head, delete_branch: deleteBranch }), () => {
        setAsking(false);
        say(msg("workspace.mergedInto", { value0: request.base }), requestPage(link));
      }, msg("workspace.merging"));
    },
    ready: () => {
      if (!request) return;
      const { number, link } = request;
      return act(() => finishDraft(folder, number), () => say(msg("workspace.readyForReview"), requestPage(link)), msg("workspace.askingForAReview"));
    },
    /** After the merge: the main branch, with what was merged into it. */
    leave: () => {
      const main = history?.sync.main;
      if (!main) return;
      return act(async () => {
        const switched = await switchBranch(folder, main);
        return switched.error ? switched : getCommits(folder, "server");
      }, () => say(msg("workspace.onWithTheLatestCommits", { value0: main })), msg("workspace.goingTo", { value0: main }));
    },
  };
}

/** Merging asks first, and remembers how. */
function useMerging(request: GitRequest | null) {
  const [confirmation, setConfirmation] = useState<{ key: string; deleteBranch: boolean } | null>(null);
  const key = request && `${request.link}:${request.head}:${request.base}`;
  const active = confirmation?.key === key ? confirmation : null;
  const [chosen, setChosen] = useState<MergeMethod | null>(null);
  const methods = request?.methods ?? [];
  return {
    asking: active !== null && request?.state === "open" && request.blocker === null,
    setAsking: (open: boolean) => setConfirmation(open && key ? { key, deleteBranch: false } : null),
    deleteBranch: active?.deleteBranch ?? false,
    setDeleteBranch: (deleteBranch: boolean) => setConfirmation(active && { ...active, deleteBranch }),
    method: methods.find((name) => name === chosen) ?? methods[0] ?? "merge",
    setMethod: setChosen,
  };
}

const UNKNOWN: GitRequestState = { available: false, missing: null, error: null, request: null };

/** The pull request of the branch: whether there is one, and what it needs. */
export function useRequest({ sessionId, ...source }: RequestSource & { sessionId: string | null }) {
  const { folder, history } = source;
  const sync = history?.sync;
  const branch = sync?.branch ?? null;
  const latest = history?.commits[0]?.id ?? "";
  const hasRequestLink = source.actions.page?.result?.kind === "request";
  const { data = UNKNOWN } = useQuery({
    queryKey: [REQUEST, folder, branch, latest],
    queryFn: () => fetchGitRequest(folder),
    enabled: Boolean(sync?.remote && branch !== null && branch !== sync.main),
    refetchInterval: (query) => (isWaiting(query.state.data?.request, hasRequestLink) ? WAITING_REFRESH_MS : REFRESH_MS),
  });
  const form = useRequestForm(folder, sessionId, `${branch}:${latest}`);
  const { missing } = data;
  const request = waitForChecks(data.request);
  const merging = useMerging(request);
  const canOpen = canCreateRequest(data, sync, hasRequestLink);
  return { request, missing, canOpen, form: { ...form, open: form.open && canOpen }, merging, ...requestActions(source, form, request) };
}

export type RequestWork = ReturnType<typeof useRequest>;
