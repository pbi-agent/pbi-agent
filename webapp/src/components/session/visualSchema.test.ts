import examples from "../../../../src/pbi_agent/models/visual_examples.json";
import { isInteractionForm } from "../../events";
import { parseVisual } from "./visualSchema";

const metric = { kind: "metric", label: "Size", default: 4 };
const table = { kind: "table", label: "Tasks", options: ["Name"], rows: [["One"]] };

it("normalizes compact grouped layouts without requiring IDs", () => {
  const form = parseVisual(JSON.stringify({ layout: "tabs", columns: 2, fields: [
    { ...metric, group: "Stats" }, { ...table, group: "Details" },
  ] }));
  expect(form?.fields.map(f => f.id)).toEqual(["field0", "field1"]);
  expect(form?.mode).toBe("display");
});

it.each([
  { ...metric, kind: "text" }, { ...metric, kind: "constructor" }, { ...metric, html: "<div />" },
  { ...table, selectable: true }, { ...table, rows: [["One", "Extra"]] },
  { ...table, rows: Array(101).fill(["One"]) }, { ...metric, kind: "progress", default: 101 },
  { kind: "preview", label: "Steps", rows: [["Only", "One", "Step"]] },
  { kind: "changes", label: "Diff", items: [{ title: "Missing", before: "A" }] },
  { kind: "donut", label: "Empty", rows: [["A", "0"], ["B", "0"]] },
  { kind: "bar", label: "Bars", rows: [["A", "1"], ["A", "2"]] },
  { fields: [metric], mode: "input" }, { fields: [metric], layout: "tabs" },
  { fields: Array(13).fill(metric) }, { fields: [metric], columns: 4 },
  { fields: [{ ...metric, id: "x" }, { ...metric, id: "x" }] },
])("rejects unsafe or invalid visual %#", payload => {
  expect(parseVisual(JSON.stringify(payload))).toBeNull();
});

it("bounds bytes before parsing, including whitespace and multibyte text", () => {
  expect(parseVisual("{")).toBeNull();
  expect(parseVisual(" ".repeat(30000) + JSON.stringify({ ...metric, default: "界".repeat(1000) }))).toBeNull();
});


it.each(Object.entries(examples))("renders the documented %s example", (_, example) => {
  expect(parseVisual(JSON.stringify(example))?.mode).toBe("display");
});

it("normalizes shorthand in grouped visuals to existing renderer props", () => {
  const form = parseVisual(JSON.stringify({ fields: [
    { kind: "progress", label: "Done", value: 0 },
    { kind: "table", label: "Tasks", headers: ["Name"], rows: [["One"]] },
    { kind: "bar", label: "Delta", rows: [["A", -1.5], ["B", "2"]] },
  ] }));
  expect(form?.fields).toEqual([
    { id: "field0", kind: "progress", label: "Done", default: 0 },
    { id: "field1", ...table },
    { id: "field2", kind: "bar", label: "Delta", rows: [["A", "-1.5"], ["B", "2"]] },
  ]);
});

it.each([
  { ...metric, value: 5 }, { ...table, headers: ["Name"] },
  { ...table, value: "x" }, { kind: "progress", label: "Done", value: 101 },
  { kind: "donut", label: "Bad", rows: [["A", -1], ["B", 2]] },
  { kind: "line", label: "Bad", rows: [["A", Number.MAX_SAFE_INTEGER + 1], ["B", 2]] },
])("rejects ambiguous or invalid aliases %#", payload => {
  expect(parseVisual(JSON.stringify(payload))).toBeNull();
});

it.each(["line", "bar"])("normalizes paired %s rows", kind => {
  const field = { kind, label: "Sales", options: ["Actual", "Plan"], rows: [["A", 1, -2], ["B", 3, 4]] };
  expect(parseVisual(JSON.stringify(field))?.fields[0].rows).toEqual([["A", "1", "-2"], ["B", "3", "4"]]);
});

it.each([
  { options: undefined }, { options: ["A", "A"] }, { options: ["A"] }, { kind: "donut" },
  { rows: [["Mon", "1", "2"], ["Tue", "3"]] },
  { rows: [["Mon", "1", "2"], ["Tue", "3", "4%"]] },
])("rejects malformed comparison %# in both visual formats", changes => {
  const field = { id: "sales", kind: "bar", label: "Sales", options: ["A", "B"],
    rows: [["Mon", "1", "2"], ["Tue", "3", "4"]], ...changes };
  expect(parseVisual(JSON.stringify(field))).toBeNull();
  expect(isInteractionForm({ mode: "display", title: "Report", fields: [field] })).toBe(false);
});

it.each(["9007199254740993", "-9007199254740993"])("rejects %s as a number but keeps it exact as a string", raw => {
  const cell = (value: string) => `{"kind":"table","label":"IDs","headers":["ID"],"rows":[[${value}]]}`;
  const metricValue = (value: string) => `{"kind":"metric","label":"ID","value":${value}}`;
  expect(parseVisual(cell(raw))).toBeNull();
  expect(parseVisual(metricValue(raw))).toBeNull();
  expect(parseVisual(cell(`"${raw}"`))?.fields[0].rows).toEqual([[raw]]);
  expect(parseVisual(metricValue(`"${raw}"`))?.fields[0].default).toBe(raw);
});
