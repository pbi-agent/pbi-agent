import { expect, it } from "vitest";
import { extensionForLanguage } from "./code-language";
import { toCsv } from "./download";

it("quotes CSV cells and neutralizes spreadsheet formulas", () => {
  expect(toCsv([["Name", "Say \"hi\", ok"], ["=HYPERLINK(\"x\")", "-5"], ["@SUM(A1)", "+1.5"], ["-cmd", "é"]]))
    .toBe("\uFEFFName,\"Say \"\"hi\"\", ok\"\r\n\"'=HYPERLINK(\"\"x\"\")\",-5\r\n'@SUM(A1),+1.5\r\n'-cmd,é\r\n");
});

it.each(["+1+2", "-1+2", "+ SUM(A1)", "- 1", "-1;2", "\uff1d1+1"])("neutralizes %j", (cell) => {
  expect(toCsv([[cell]])).toBe(`\uFEFF'${cell}\r\n`);
});

it.each(["-5", "+1.5", "-.5", "-87.5%", "-1e-7", "-", "=".padStart(3, "a")])("keeps %j as it is", (cell) => {
  expect(toCsv([[cell]])).toBe(`\uFEFF${cell}\r\n`);
});

it.each([["python", "py"], ["ts", "ts"], ["bash", "sh"], ["mermaid", "mmd"], ["whatever", "txt"], [undefined, "txt"]])(
  "maps language %s to .%s", (language, extension) => {
    expect(extensionForLanguage(language)).toBe(extension);
  },
);
