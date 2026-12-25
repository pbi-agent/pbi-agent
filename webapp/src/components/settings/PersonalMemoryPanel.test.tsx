import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { fetchPersonalMemory, changePersonalMemory } from "../../api";
import { renderWithProviders } from "../../test/render";
import { useSettingsDialog } from "../../hooks/useSettingsDialog";
import { PersonalMemoryPanel } from "./PersonalMemoryPanel";

vi.mock("../../api", () => ({
  fetchPersonalMemory: vi.fn(),
  changePersonalMemory: vi.fn(),
}));
const empty = { enabled: true, entries: [] };

it("disables learning with memory and restores saved entries", async () => {
  const user = userEvent.setup();
  vi.mocked(fetchPersonalMemory).mockResolvedValue(empty);
  vi.mocked(changePersonalMemory).mockResolvedValue({
    ...empty,
    enabled: false,
  });
  renderWithProviders(<PersonalMemoryPanel />);
  const toggle = await screen.findByRole("switch", { name: "Personal memory" });
  expect(screen.getAllByRole("switch")).toHaveLength(1);
  expect(toggle).toBeChecked();
  await user.click(toggle);
  await waitFor(() => expect(toggle).not.toBeChecked());
  expect(vi.mocked(changePersonalMemory).mock.calls.at(-1)?.[0]).toEqual({
    action: "settings",
    enabled: false,
  });
  vi.mocked(changePersonalMemory).mockResolvedValue({
    ...empty,
    entries: [
      {
        id: 1,
        category: "general",
        content: "Concise answers",
        pinned: false,
        source: "manual",
        created_at: "",
        updated_at: "",
      },
    ],
  });
  await user.click(screen.getByRole("button", { name: "Add memory" }));
  await user.type(
    screen.getByRole("textbox", { name: "Memory" }),
    "Concise answers",
  );
  await user.click(screen.getByRole("button", { name: "Save memory" }));
  await screen.findByRole("button", { name: "Pin" });
  expect(vi.mocked(changePersonalMemory).mock.calls.at(-1)?.[0]).toMatchObject({
    action: "add",
    category: "general",
    content: "Concise answers",
  });
});

it("shows the pin icon only when pinned and marks Delete as destructive", async () => {
  const user = userEvent.setup();
  const entry = {
    id: 1,
    category: "general",
    content: "Concise answers",
    pinned: false,
    source: "manual",
    created_at: "",
    updated_at: "",
  } as const;
  vi.mocked(fetchPersonalMemory).mockResolvedValue({ ...empty, entries: [entry] });
  vi.mocked(changePersonalMemory).mockResolvedValue({
    ...empty,
    entries: [{ ...entry, pinned: true }],
  });
  renderWithProviders(<PersonalMemoryPanel />);
  const pin = await screen.findByRole("button", { name: "Pin", pressed: false });
  expect(pin.querySelector("svg")).toBeNull();
  await user.click(pin);
  const unpin = await screen.findByRole("button", { name: "Unpin", pressed: true });
  expect(unpin.querySelector("svg")).toBeInTheDocument();
  const remove = screen.getByRole("button", { name: "Delete" });
  expect(remove).toHaveAttribute("data-variant", "destructive");
  expect(remove.querySelector("svg")).toBeInTheDocument();
});

it("scrolls into view once its entries load when memory is opened directly", async () => {
  const scrollIntoView = vi.spyOn(Element.prototype, "scrollIntoView").mockImplementation(() => {});
  let load: (state: Awaited<ReturnType<typeof fetchPersonalMemory>>) => void = () => {};
  vi.mocked(fetchPersonalMemory).mockReturnValue(new Promise((resolve) => { load = resolve; }));
  useSettingsDialog.getState().openMemory();
  renderWithProviders(<PersonalMemoryPanel />);
  expect(scrollIntoView).not.toHaveBeenCalled();
  load({ enabled: true, entries: [] });
  await screen.findByRole("switch", { name: "Personal memory" });
  expect(scrollIntoView).toHaveBeenCalledTimes(1);
  expect(useSettingsDialog.getState().memoryRequested).toBe(false);
  act(() => useSettingsDialog.setState(useSettingsDialog.getInitialState()));
  scrollIntoView.mockRestore();
});
