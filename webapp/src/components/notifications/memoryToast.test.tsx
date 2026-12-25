import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { useSettingsDialog } from "../../hooks/useSettingsDialog";
import { renderWithProviders } from "../../test/render";
import type { WebEventOf } from "../../types";
import { Dialog, DialogContent, DialogTitle } from "../ui/dialog";
import { Toaster } from "../ui/sonner";
import { showMemoryToast } from "./memoryToast";

function show(action: WebEventOf<"memory_changed">["payload"]["action"]) {
  act(() => {
    showMemoryToast({
      seq: 1,
      created_at: "2026-05-02T12:00:00.000Z",
      type: "memory_changed",
      payload: { action, content: "Prefers Go." },
    });
  });
}

afterEach(() => {
  act(() => {
    toast.dismiss();
    useSettingsDialog.setState(useSettingsDialog.getInitialState());
  });
});

it.each([
  ["add", "Memory added"],
  ["update", "Memory updated"],
  ["delete", "Memory deleted"],
] as const)("shows the %s action and the content", async (action, title) => {
  renderWithProviders(<Toaster closeButton />);
  show(action);
  expect(await screen.findByText(title)).toBeInTheDocument();
  expect(screen.getByText("Prefers Go.")).toBeInTheDocument();
});

it("opens saved memories and closes the toast", async () => {
  renderWithProviders(<Toaster closeButton />);
  show("add");
  await userEvent.click(await screen.findByRole("button", { name: "Open memory" }));
  expect(useSettingsDialog.getState()).toMatchObject({ requested: true, activeTab: "profile" });
  await waitFor(() => expect(screen.queryByText("Prefers Go.")).not.toBeInTheDocument());
});

it("leaves an open dialog alone when the toast is dismissed", async () => {
  const onOpenChange = vi.fn();
  renderWithProviders(
    <>
      <Toaster closeButton />
      <Dialog open onOpenChange={onOpenChange}>
        <DialogContent aria-describedby={undefined}><DialogTitle>Edit</DialogTitle></DialogContent>
      </Dialog>
    </>,
  );
  show("add");
  await userEvent.click(await screen.findByLabelText("Close toast"));
  await waitFor(() => expect(screen.queryByText("Prefers Go.")).not.toBeInTheDocument());
  expect(onOpenChange).not.toHaveBeenCalled();
});
