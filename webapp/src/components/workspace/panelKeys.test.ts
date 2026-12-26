import { afterEach, describe, expect, it } from "vitest";
import { claimFocus } from "./claimFocus";
import { plainKey } from "./panelKeys";

function press(init: KeyboardEventInit, target: Element = document.body): string | null {
  let key: string | null = null;
  const read = (event: Event) => { key = plainKey(event as KeyboardEvent); };
  target.addEventListener("keydown", read, { once: true });
  target.dispatchEvent(new KeyboardEvent("keydown", init));
  return key;
}

afterEach(() => {
  document.body.innerHTML = "";
});

describe("plainKey", () => {
  it("names keys pressed on their own, on any keyboard layout", () => {
    expect(press({ key: "j" })).toBe("j");
    expect(press({ key: "J", shiftKey: true })).toBe("shift+j");
    // French keyboards need Shift for these signs.
    expect(press({ key: "/", shiftKey: true })).toBe("/");
    expect(press({ key: "?", shiftKey: true })).toBe("?");
    for (const modifier of ["ctrlKey", "metaKey", "altKey"]) expect(press({ key: "f", [modifier]: true })).toBeNull();
  });

  it("leaves typing alone", () => {
    document.body.innerHTML = '<input><textarea></textarea><div class="xterm"><div id="cell"></div></div><button></button>';
    expect(press({ key: "j" }, document.querySelector("input")!)).toBeNull();
    expect(press({ key: "j" }, document.querySelector("textarea")!)).toBeNull();
    expect(press({ key: "j" }, document.querySelector("#cell")!)).toBeNull();
    expect(press({ key: "j" }, document.querySelector("button")!)).toBe("j");
  });
});

describe("claimFocus", () => {
  it("takes the focus from the chat and from a hidden view, but not from the rest of the panel", () => {
    document.body.innerHTML = `
      <textarea></textarea>
      <aside data-workspace-panel="beside"><button></button><div hidden><i tabindex="0"></i></div><main tabindex="0"></main></aside>`;
    const [chat, tab, old, page] = ["textarea", "button", "i", "main"].map((name) => document.querySelector<HTMLElement>(name)!);
    chat.focus();
    claimFocus(page);
    expect(page).toHaveFocus();
    tab.focus();
    claimFocus(page);
    expect(tab).toHaveFocus();
    old.focus();
    claimFocus(page);
    expect(page).toHaveFocus();
  });
});
