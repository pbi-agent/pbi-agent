import { Linter } from "eslint";
import { expect, it } from "vitest";
import rule from "./no-ui-literals.mjs";

function check(source) {
  return new Linter().verify(source, {
    languageOptions: { parserOptions: { ecmaFeatures: { jsx: true } } },
    plugins: { i18n: { rules: { literals: rule } } },
    rules: { "i18n/literals": "error" },
  }, { filename: "src/components/Example.js" });
}

it.each([
  '<button>Save changes</button>',
  '<img alt="A new file" />',
  '<Panel aria-label={open ? t("close") : "Open"} />',
  '<input placeholder={hint ?? "Find files"} />',
  '<div>{active && `Hello ${name}`}</div>',
  '<div>{"Hello " + name}</div>',
  'const action = { label: "Delete" };',
  'const action = { get label() { return "Delete"; } };',
  'const action = { get label() { if (busy) return "Deleting"; return t("delete"); } };',
  'const action = { label: () => "Delete" };',
  '<Panel heading="Recent files" />',
  '<List emptyText="Nothing here" />',
  '<div aria-roledescription="Sortable item" />',
  'toast.error("Could not save");',
  'setSaveError("Could not save");',
])("rejects untranslated UI in %s", source => {
  expect(check(source)).toMatchObject([{ messageId: "untranslated" }]);
});

it("allows translation calls, user text, protocol values and prompts", () => {
  expect(check(`const draft = { prompt: "Run the tests", labelKey: "run" };
    <button className="text-primary" onClick={() => respond("Allow")} aria-label={t("action")}>
      {kind === "command" ? msg("run") : userText} — {count}
    </button>`)).toEqual([]);
});
