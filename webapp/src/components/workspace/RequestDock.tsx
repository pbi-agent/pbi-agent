import { useTranslation } from "react-i18next";
import { msg } from "@/i18n";
import { CheckIcon, CircleDashedIcon, ExternalLinkIcon, GitMergeIcon, GitPullRequestIcon, SparklesIcon, XIcon } from "lucide-react";
import { useEffect, useId, useRef } from "react";
import { cn } from "@/lib/utils";
import type { GitRequest } from "../../types";
import { Button } from "../ui/button";
import { Checkbox } from "../ui/checkbox";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "../ui/dropdown-menu";
import { InputGroup, InputGroupAddon, InputGroupInput, InputGroupTextarea } from "../ui/input-group";
import { PulseGrid } from "../ui/pulse-grid";
import { Reveal } from "../ui/reveal";
import { Segmented, SegmentedItem } from "../ui/segmented";
import type { RequestWork } from "./useRequest";

const NEEDS: Record<NonNullable<GitRequest["blocker"]>, string> = {
  get draft() { return msg("workspace.draft"); },
  get conflict() { return msg("workspace.hasConflicts"); },
  get behind() { return msg("workspace.needsTheLatestCommits"); },
  get checks_failed() { return msg("workspace.checksFailed"); },
  get checks_running() { return msg("workspace.waitingForChecks"); },
  get changes_requested() { return msg("workspace.changesRequested"); },
  get review() { return msg("workspace.waitingForAReview"); },
  get permission() { return msg("workspace.waitingForTheMaintainers"); },
  get rules() { return msg("workspace.theServerDoesNotAllowMergingYet"); },
  get unknown() { return msg("workspace.theServerIsLookingAtIt"); },
};

const METHODS = { get merge() { return msg("workspace.mergeCommit"); }, get squash() { return msg("workspace.oneCommit"); }, get rebase() { return msg("workspace.rebase"); } } as const;

type Check = GitRequest["checks"][number];

const CHECK_LINK = "inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-sm tabular-nums underline-offset-4 outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring/60 [&_svg]:size-3.5";

/** Leads to the log of what failed: at once if it is one check, else through a list. */
function FailedChecks({ failed, title }: { failed: Check[]; title: string }) {
  const { t: msg } = useTranslation("ui");
  const text = msg("workspace.failed", { value0: failed.length });
  const links = failed.filter((check) => check.link);
  if (failed.length === 1 && links[0]?.link) {
    return (
      <a href={links[0].link} target="_blank" rel="noreferrer" className={cn(CHECK_LINK, "text-destructive")} aria-label={msg("workspace.openTheFailedCheck", { value0: links[0].name })} title={title}>
        <XIcon aria-hidden="true" />
        <span className="max-w-32 truncate">{links[0].name}</span>
        {msg("shared.failed")}
      </a>
    );
  }
  if (!links.length) return <span className="inline-flex shrink-0 items-center gap-1 text-destructive tabular-nums [&_svg]:size-3.5" title={title}><XIcon aria-hidden="true" />{text}</span>;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button type="button" className={cn(CHECK_LINK, "text-destructive")} aria-label={msg("workspace.showChecks", { value0: text })} title={title}>
          <XIcon aria-hidden="true" />
          {text}
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent side="top" align="end" aria-label={msg("workspace.failedChecks")} className="max-h-72 w-max max-w-80 overflow-y-auto">
        {links.map(({ name, link }) => (
          <DropdownMenuItem key={`${name} ${link}`} asChild>
            <a href={link ?? undefined} target="_blank" rel="noreferrer">
              <XIcon aria-hidden="true" className="text-destructive" />
              <span className="min-w-0 flex-1 truncate">{name}</span>
              <ExternalLinkIcon aria-hidden="true" />
            </a>
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** How far the checks are. Failed ones follow on their own, but never hide that others still run. */
function Checks({ checks, link }: { checks: Check[]; link: string }) {
  const { t: msg } = useTranslation("ui");
  const having = (state: Check["state"]) => checks.filter((check) => check.state === state);
  const [failed, running, passed] = [having("failed"), having("running").length, having("passed").length];
  const title = checks.map(({ name, state }) => `${name}: ${state}`).join("\n");
  const Icon = running ? CircleDashedIcon : CheckIcon;
  const text = !running ? msg("workspace.passed", { value0: passed }) : failed.length ? msg("workspace.running", { value0: running }) : msg("workspace.ofPassed", { value0: passed, value1: passed + running });
  return (
    <>
      {running || (passed && !failed.length) ? (
        <a
          href={`${link}/checks`}
          target="_blank"
          rel="noreferrer"
          className={cn(CHECK_LINK, running ? "text-usage-amber" : "text-(--color-success)")}
          aria-label={msg("workspace.checks", { value0: text })}
          title={title}
        >
          <Icon aria-hidden="true" className={cn(running && "motion-safe:animate-spin")} />
          {text}
        </a>
      ) : null}
      {failed.length ? <FailedChecks failed={failed} title={title} /> : null}
    </>
  );
}

/** Something the agent can do about the pull request. */
type Fix = { label: string; run: () => void };

/** One line about the pull request. It leads to its page. */
function RequestLine({ request, fix }: { request: GitRequest; fix: Fix | null }) {
  const { t: msg } = useTranslation("ui");
  const merged = request.state === "merged";
  const Icon = merged ? GitMergeIcon : GitPullRequestIcon;
  const need = merged ? msg("workspace.mergedInto", { value0: request.base }) : request.blocker ? NEEDS[request.blocker] : request.approved ? msg("workspace.approved") : msg("workspace.readyToMerge");
  const hasFailed = request.checks.some((check) => check.state === "failed");
  return (
    <div className="flex min-h-7 min-w-0 items-center gap-2 px-2 text-xs" aria-label={msg("workspace.pullRequest")} role="group">
      <Icon aria-hidden="true" className={cn("size-3.5 shrink-0", merged ? "text-primary" : "text-muted-foreground")} />
      <a href={request.link} target="_blank" rel="noreferrer" title={request.title} className="mr-auto min-w-0 truncate font-medium underline-offset-4 outline-none hover:underline focus-visible:underline">
        <span className="text-muted-foreground tabular-nums">#{request.number}</span> {request.title}
      </a>
      {/* In a narrow panel, running and failed checks say enough. */}
      <span className={cn("shrink-0 text-muted-foreground", hasFailed && request.blocker === "checks_running" && "hidden @lg/panel:inline")}>{need}</span>
      {merged ? null : <Checks checks={request.checks} link={request.link} />}
      {fix ? (
        <Button type="button" size="xs" variant="secondary" aria-label={fix.label} title={msg("workspace.putsTheTaskIntoThePromptBox", { value0: fix.label })} onClick={fix.run}>
          <SparklesIcon aria-hidden="true" />{msg("workspace.fix")}
        </Button>
      ) : null}
    </div>
  );
}

function RequestForm({ form, disabled }: { form: RequestWork["form"]; disabled: boolean }) {
  const { t: msg } = useTranslation("ui");
  const id = useId();
  const title = useRef<HTMLInputElement>(null);
  useEffect(() => title.current?.focus({ preventScroll: true }), []);
  const blocked = disabled || form.writing;
  return (
    <div className="flex flex-col gap-1.5 pb-1.5">
      <InputGroup>
        <InputGroupInput
          ref={title}
          aria-label={msg("workspace.titleOfThePullRequest")}
          placeholder={msg("common.title")}
          readOnly={blocked}
          value={form.title}
          onChange={(event) => form.type({ title: event.target.value })}
        />
      </InputGroup>
      <InputGroup>
        <InputGroupTextarea
          aria-label={msg("workspace.descriptionOfThePullRequest")}
          placeholder={msg("workspace.whatChangesAndWhy")}
          className="max-h-64 min-h-24"
          readOnly={blocked}
          value={form.body}
          onChange={(event) => form.type({ body: event.target.value })}
        />
        <InputGroupAddon align="block-end" className="min-h-8">
          {form.writing ? <span role="status" className="flex items-center gap-2 text-xs font-normal"><PulseGrid />{msg("workspace.writingTheDescription")}</span> : null}
          {form.error ? <span className="truncate text-xs font-normal" title={form.error}>{msg("workspace.noDescriptionCouldBeWritten")}</span> : null}
          <label htmlFor={id} className="ml-auto flex cursor-pointer items-center gap-2 text-xs font-normal">
            <Checkbox id={id} checked={form.draft} onCheckedChange={(checked) => form.setDraft(checked === true)} />
            {msg("workspace.draft")}
          </label>
        </InputGroupAddon>
      </InputGroup>
    </div>
  );
}

function MergeChoice({ request, merging, running }: { request: GitRequest; merging: RequestWork["merging"]; running: boolean }) {
  const id = useId();
  const { t: msg } = useTranslation("ui");
  return (
    <div className="flex flex-wrap items-center gap-2 px-2 pb-1.5 text-xs" role="group" aria-label={msg("workspace.howToMerge")}>
      <span>{msg("workspace.mergeNumber")}{request.number} {msg("workspace.into")} <strong>{request.base}</strong> {msg("workspace.forEveryone")}</span>
      {request.methods.length > 1 ? (
        <Segmented aria-label={msg("workspace.mergeAs")} value={merging.method} onValueChange={merging.setMethod}>
          {request.methods.map((method) => <SegmentedItem key={method} value={method}>{METHODS[method]}</SegmentedItem>)}
        </Segmented>
      ) : <span className="text-muted-foreground">{msg("shared.as")} {METHODS[merging.method]}</span>}
      <label htmlFor={id} className="flex w-full cursor-pointer items-center gap-2">
        <Checkbox id={id} disabled={running} checked={merging.deleteBranch} onCheckedChange={(checked) => merging.setDeleteBranch(checked === true)} />
        {msg("workspace.deleteBranchAfterMerge")}
      </label>
    </div>
  );
}

/** The pull request above the next step: its state, or what is needed to open or merge it. */
export function RequestDock({ work, running, fix }: {
  work: RequestWork;
  running: boolean;
  /** Hands a problem to the agent, unless that is the next step anyway. */
  fix: Fix | null;
}) {
  const { request, form, merging } = work;
  return (
    <>
      {request ? <RequestLine request={request} fix={fix} /> : null}
      <Reveal open={form.open} from="end">
        <RequestForm form={form} disabled={running} />
      </Reveal>
      <Reveal open={merging.asking} from="end">{request ? <MergeChoice request={request} merging={merging} running={running} /> : null}</Reveal>
    </>
  );
}
