import { computerCall } from "./computerActions";

it("describes each action in plain words", () => {
  const call = computerCall({
    intent: "Rename the sheet",
    app: "Numbers",
    actions: [
      { type: "screenshot" },
      { type: "double_click", x: 212.4, y: 64 },
      { type: "click", ref: "e12", modifiers: "cmd" },
      { type: "drag", x: 1, y: 2, to_x: 3, to_y: 4 },
      { type: "type", text: "Q3 sales" },
      { type: "key", keys: "down", repeat: 3 },
      { type: "scroll" },
      { type: "find", text: "Save" },
      { type: "find" },
      { type: "zoom", x: 5, y: 6, width: 10, height: 10 },
      { type: "wait", seconds: 2 },
      { type: "click", name: "Save" },
      { type: "set", name: "Size", text: "Large" },
      { type: "set", ref: "e4", text: "40" },
      { type: "wait", text: "Saved" },
      { type: "wait", text: "Loading", gone: true },
      { type: "open_app", text: "Mail" },
      { type: "list_apps" },
      { type: "something_new" },
    ],
  });

  expect(call.intent).toBe("Rename the sheet");
  expect(call.target).toBe("Numbers");
  expect(call.steps).toEqual([
    "Look at the screen",
    "Double-click 212, 64",
    "cmd+Click e12",
    "Drag 1, 2 to 3, 4",
    "Type “Q3 sales”",
    "Press down 3 times",
    "Scroll down",
    "Find “Save”",
    "List the controls",
    "Zoom in at 5, 6",
    "Wait 2 s",
    "Click “Save”",
    "Set “Size” to “Large”",
    "Set e4 to “40”",
    "Wait for “Saved”",
    "Wait for “Loading” to go away",
    "Open “Mail”",
    "List running apps",
    "something_new",
  ]);
});

it("reads serialized arguments and tolerates broken ones", () => {
  expect(computerCall('{"actions":[{"type":"screenshot"}]}')).toEqual({
    intent: "Desktop",
    target: "Full screen",
    steps: ["Look at the screen"],
  });
  expect(computerCall("{oops").steps).toEqual([]);
  expect(computerCall({ actions: [null, "x"] }).steps).toEqual(["", ""]);
});
