import { useEffect, useState } from "react";
import type { MathPlugin } from "@streamdown/math";

let loaded: MathPlugin | null = null;
let loading: Promise<MathPlugin | null> | null = null;

export function loadMathPlugin(): Promise<MathPlugin | null> {
  loading ??= Promise.all([import("@streamdown/math"), import("katex/dist/katex.min.css")])
    .then(([{ createMathPlugin }]) => {
      loaded = createMathPlugin({ errorColor: "var(--muted-foreground)" });
      return loaded;
    })
    .catch((error) => {
      console.warn("[pbi-agent] failed to load math rendering", error);
      return null;
    });
  return loading;
}

/** KaTeX plugins, fetched the first time a message contains `$$`. */
export function useMathPlugin(text: string): MathPlugin | null {
  const needed = text.includes("$$");
  const [plugin, setPlugin] = useState(loaded);
  useEffect(() => {
    if (!needed || plugin) return;
    let cancelled = false;
    void loadMathPlugin().then((next) => {
      if (!cancelled) setPlugin(next);
    });
    return () => {
      cancelled = true;
    };
  }, [needed, plugin]);
  return needed ? plugin : null;
}
