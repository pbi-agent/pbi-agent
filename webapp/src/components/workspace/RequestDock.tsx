import { CheckIcon, CircleDashedIcon, GitMergeIcon, GitPullRequestIcon, XIcon } from "lucide-react";
import { useEffect, useId, useRef } from "react";
import { cn } from "@/lib/utils";
import type { GitRequest } from "../../types";
import { Checkbox } from "../ui/checkbox";
import { InputGroup, InputGroupAddon, InputGroupInput, InputGroupTextarea } from "../ui/input-group";
import { PulseGrid } from "../ui/pulse-grid";
import { Reveal } from "../ui/reveal";
import { Segmented, SegmentedItem } from "../ui/segmented";
import type { RequestWork } from "./useRequest";

const NEEDS: Record<NonNullable<GitRequest["blocker"]>, string> = {
  draft: "Draft",
  conflict: "Has conflicts",
  behind: "Needs the latest commits",
  checks_failed: "Checks failed",
  checks_running: "Waiting for checks",
  changes_requested: "Changes requested",
  review: "Waiting for a review",
  permission: "Waiting for the maintainers",
  rules: "The server does not allow merging yet",
  unknown: "The server is looking at it",
};

const METHODS = { merge: "Merge commit", squash: "One commit", rebase: "Rebase" } as const;

function Checks({ checks }: { checks: GitRequest["checks"] }) {
  const count = (state: GitRequest["checks"][number]["state"]) => checks.filter((check) => check.state === state).length;
  const [failed, running, passed] = [count("failed"), count("running"), count("passed")];
  if (!failed && !running && !passed) return null;
  const Icon = failed ? XIcon : running ? CircleDashedIcon : CheckIcon;
  const text = failed ? `${failed} failed` : running ? `${passed} of ${passed + running} passed` : `${passed} passed`;
  return (
    <span
      className={cn("inline-flex shrink-0 items-center gap-1 tabular-nums [&_svg]:size-3.5", failed ? "text-destructive" : running ? "text-usage-amber" : "text-(--color-success)")}
      aria-label={`Checks: ${text}`}
      title={checks.map(({ name, state }) => `${name}: ${state}`).join("\n")}
    >
      <Icon aria-hidden="true" className={cn(running && !failed && "motion-safe:animate-spin")} />
      {text}
    </span>
  );
}

/** One line about the pull request. It leads to its page. */
function RequestLine({ request }: { request: GitRequest }) {
  const merged = request.state === "merged";
  const Icon = merged ? GitMergeIcon : GitPullRequestIcon;
  const need = merged ? `Merged into ${request.base}` : request.blocker ? NEEDS[request.blocker] : request.approved ? "Approved" : "Ready to merge";
  return (
    <div className="flex min-h-7 min-w-0 items-center gap-2 px-2 text-xs" aria-label="Pull request" role="group">
      <Icon aria-hidden="true" className={cn("size-3.5 shrink-0", merged ? "text-primary" : "text-muted-foreground")} />
      <a href={request.link} target="_blank" rel="noreferrer" title={request.title} className="min-w-0 truncate font-medium underline-offset-4 outline-none hover:underline focus-visible:underline">
        <span className="text-muted-foreground tabular-nums">#{request.number}</span> {request.title}
      </a>
      <span className="ml-auto shrink-0 text-muted-foreground">{need}</span>
      {merged ? null : <Checks checks={request.checks} />}
    </div>
  );
}

function RequestForm({ form, disabled }: { form: RequestWork["form"]; disabled: boolean }) {
  const id = useId();
  const title = useRef<HTMLInputElement>(null);
  useEffect(() => title.current?.focus({ preventScroll: true }), []);
  const blocked = disabled || form.writing;
  return (
    <div className="flex flex-col gap-1.5 pb-1.5">
      <InputGroup>
        <InputGroupInput
          ref={title}
          aria-label="Title of the pull request"
          placeholder="Title"
          readOnly={blocked}
          value={form.title}
          onChange={(event) => form.type({ title: event.target.value })}
        />
      </InputGroup>
      <InputGroup>
        <InputGroupTextarea
          aria-label="Description of the pull request"
          placeholder="What changes, and why?"
          className="max-h-64 min-h-24"
          readOnly={blocked}
          value={form.body}
          onChange={(event) => form.type({ body: event.target.value })}
        />
        <InputGroupAddon align="block-end" className="min-h-8">
          {form.writing ? <span role="status" className="flex items-center gap-2 text-xs font-normal"><PulseGrid />Writing the description</span> : null}
          {form.error ? <span className="truncate text-xs font-normal" title={form.error}>No description could be written</span> : null}
          <label htmlFor={id} className="ml-auto flex cursor-pointer items-center gap-2 text-xs font-normal">
            <Checkbox id={id} checked={form.draft} onCheckedChange={(checked) => form.setDraft(checked === true)} />
            Draft
          </label>
        </InputGroupAddon>
      </InputGroup>
    </div>
  );
}

function MergeChoice({ request, merging }: { request: GitRequest; merging: RequestWork["merging"] }) {
  return (
    <div className="flex flex-wrap items-center gap-2 px-2 pb-1.5 text-xs" role="group" aria-label="How to merge">
      <span>Merge #{request.number} into <strong>{request.base}</strong> for everyone</span>
      {request.methods.length > 1 ? (
        <Segmented aria-label="Merge as" value={merging.method} onValueChange={merging.setMethod}>
          {request.methods.map((method) => <SegmentedItem key={method} value={method}>{METHODS[method]}</SegmentedItem>)}
        </Segmented>
      ) : <span className="text-muted-foreground">as: {METHODS[merging.method]}</span>}
    </div>
  );
}

/** The pull request above the next step: its state, or what is needed to open or merge it. */
export function RequestDock({ work, running }: { work: RequestWork; running: boolean }) {
  const { request, form, merging } = work;
  return (
    <>
      {request ? <RequestLine request={request} /> : null}
      <Reveal open={form.open} from="end">
        <RequestForm form={form} disabled={running} />
      </Reveal>
      <Reveal open={merging.asking} from="end">{request ? <MergeChoice request={request} merging={merging} /> : null}</Reveal>
    </>
  );
}
