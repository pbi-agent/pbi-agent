import { languageForPath } from "@/lib/code-language";
import { workspaceMediaKind } from "../session/WorkspaceMediaPreview";

const LABELS: Record<string, string> = {
  bash: "Shell", cpp: "C++", csharp: "C#", css: "CSS", dotenv: "Environment", graphql: "GraphQL", hcl: "HCL", html: "HTML",
  ini: "INI", javascript: "JavaScript", json: "JSON", json5: "JSON5", jsonc: "JSON", jsx: "JSX", less: "Less", make: "Makefile",
  mdx: "MDX", php: "PHP", powershell: "PowerShell", sql: "SQL", toml: "TOML", tsx: "TSX", typescript: "TypeScript", xml: "XML",
  yaml: "YAML", scss: "SCSS",
};

/** Name of the language a file is written in, as people write it. */
export function languageLabel(path: string): string | null {
  const media = workspaceMediaKind(path);
  if (media) return media[0].toUpperCase() + media.slice(1);
  const language = languageForPath(path);
  if (!language) return null;
  return LABELS[language] ?? language[0].toUpperCase() + language.slice(1);
}

export function plural(count: number, noun: string): string {
  return `${count.toLocaleString("en-US")} ${noun}${count === 1 ? "" : "s"}`;
}
