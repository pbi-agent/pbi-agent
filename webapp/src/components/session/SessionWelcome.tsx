import { useContext } from "react";
import { SessionActionsContext } from "./sessionActions";
import { Button } from "../ui/button";
import {
  AtSignIcon,
  SparklesIcon,
  SlashIcon,
  TerminalIcon,
  WandSparklesIcon,
} from "lucide-react";
import { Kbd } from "../ui/kbd";
import {
  Empty,
  EmptyContent,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "../ui/empty";

type Tip = {
  icon: React.ComponentType<{ className?: string }>;
  kbd: string;
  label: string;
};

const TIPS: Tip[] = [
  {
    icon: SparklesIcon,
    kbd: "$",
    label: "Use a skill",
  },
  {
    icon: SlashIcon,
    kbd: "/",
    label: "Insert a saved command",
  },
  {
    icon: TerminalIcon,
    kbd: "!",
    label: "Run a shell command",
  },
  {
    icon: AtSignIcon,
    kbd: "@",
    label: "Reference a workspace file",
  },
];

const SUGGESTIONS = [
  ["Explore workspace", "Explain the structure of this workspace and its main entry points."],
  ["Review changes", "Review the current changes for bugs and missing tests."],
  ["Run tests", "Run the relevant tests and summarize any failures."],
];

export function SessionWelcome() {
  const actions = useContext(SessionActionsContext);
  return (
    <Empty>
      <EmptyHeader role="status" aria-live="polite">
        <EmptyMedia variant="icon" className="size-10 [&_svg:not([class*='size-'])]:size-5">
          <WandSparklesIcon />
        </EmptyMedia>
        <EmptyTitle>{'>'}_ work smart</EmptyTitle>
      </EmptyHeader>
      <EmptyContent>
        <p className="text-sm text-muted-foreground">Send any prompt to begin</p>
        {actions && (
          <div className="flex flex-wrap justify-center gap-2">
            {SUGGESTIONS.map(([label, prompt]) => (
              <Button key={label} type="button" size="sm" variant="outline" onClick={() => actions.suggest(prompt)}>
                {label}
              </Button>
            ))}
          </div>
        )}
        <ul className="grid w-full gap-1 text-left">
          {TIPS.map(({ icon: Icon, label, kbd }) => {
            const hint = (
              <>
                <Icon aria-hidden="true" className="size-4" />
                <span className="flex-1 text-left">{label}</span>
                <Kbd>{kbd}</Kbd>
              </>
            );
            return (
              <li key={kbd} className="text-muted-foreground">
                {actions ? (
                  <Button type="button" variant="ghost" className="w-full" onClick={() => actions.suggest(kbd)}>
                    {hint}
                  </Button>
                ) : <span className="flex items-center gap-2 text-sm">{hint}</span>}
              </li>
            );
          })}
        </ul>
      </EmptyContent>
    </Empty>
  );
}
