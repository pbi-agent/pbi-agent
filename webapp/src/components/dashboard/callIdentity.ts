import { msg } from "@/i18n";
import type englishUI from "@/i18n/en-ui.json";

const providers = new Map(
  Object.entries({
    chatgpt: "ChatGPT",
    github_copilot: "GitHub Copilot",
    openai: "OpenAI",
    google: "Google",
    anthropic: "Anthropic",
    xai: "xAI",
    openrouter: "OpenRouter",
    ollama: "Ollama",
  }),
);

export function modelIdentity(key: string) {
  const [provider, ...parts] = key.slice(4).split("/");
  const model = parts.join("/");
  return {
    provider: provider === "?" ? msg("observability.unknownProvider") : (providers.get(provider) ?? provider),
    model: model === "?" ? msg("dashboard.unknownModel") : model,
  };
}

export function callLabel(key: string) {
  if (key.startsWith("tool:")) return key === "tool:?" ? msg("observability.unknownTool") : key.slice(5);
  if (!key.startsWith("api:")) return key;
  const { provider, model } = modelIdentity(key);
  return `${provider} / ${model}`;
}

type ToolKey = keyof typeof englishUI.observability.toolPurpose;
export function toolPurpose(name: string) {
  return msg(`observability.toolPurpose.${name as ToolKey}`, {
    defaultValue: msg("observability.otherTool"),
  });
}
