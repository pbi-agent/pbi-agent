import { act } from "@testing-library/react";
import { i18n } from "../i18n";

/** Exercise a live switch without re-rendering the root or leaking locale to later tests. */
export async function inFrench(check: () => void | Promise<void>) {
  const initial = i18n.language;
  try {
    await act(async () => { await i18n.changeLanguage("fr"); });
    await check();
  } finally {
    await act(async () => { await i18n.changeLanguage(initial); });
  }
}
