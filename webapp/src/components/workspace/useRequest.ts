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

function isWaiting(request: GitRequest | null | undefined): boolean {
  return request?.blocker === "unknown" || Boolean(request?.checks.some((check) => check.state === "running"));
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
    merge: (method: MergeMethod, done: () => void) => {
      if (!request) return;
      const { number, head, link } = request;
      return act(() => mergeRequest(folder, { number, method, head }), () => {
        done();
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
  const [asking, setAsking] = useState(false);
  const [chosen, setChosen] = useState<MergeMethod | null>(null);
  const methods = request?.methods ?? [];
  return {
    asking: asking && request?.state === "open" && request.blocker === null,
    setAsking,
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
  const { data = UNKNOWN } = useQuery({
    queryKey: [REQUEST, folder, branch, latest],
    queryFn: () => fetchGitRequest(folder),
    enabled: Boolean(sync?.remote && branch !== null && branch !== sync.main),
    refetchInterval: (query) => (isWaiting(query.state.data?.request) ? WAITING_REFRESH_MS : REFRESH_MS),
  });
  const form = useRequestForm(folder, sessionId, `${branch}:${latest}`);
  const { request, missing } = data;
  const merging = useMerging(request);
  const canOpen = data.available && request === null && Boolean(sync?.main_ahead);
  return { request, missing, canOpen, form: { ...form, open: form.open && canOpen }, merging, ...requestActions(source, form, request) };
}

export type RequestWork = ReturnType<typeof useRequest>;
