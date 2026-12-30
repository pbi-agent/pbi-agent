// Main sessions share a draft. Each running sub-agent has a private draft.
const drafts = new Map<string, string>();

export function getComposerDraft(key = "main"): string {
  return drafts.get(key) ?? "";
}

export function setComposerDraft(text: string, key = "main"): void {
  if (text) drafts.set(key, text);
  else drafts.delete(key);
}

export function resetComposerDraft(): void {
  drafts.clear();
}
