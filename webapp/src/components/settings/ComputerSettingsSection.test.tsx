import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { fetchComputerStatus, requestComputerPermissions } from "../../api";
import { renderWithProviders } from "../../test/render";
import { ComputerSettingsSection } from "./ComputerSettingsSection";

vi.mock("../../api", () => ({
  fetchComputerStatus: vi.fn(),
  requestComputerPermissions: vi.fn(),
}));

const computer = { full_screen: true, blocked_apps: ["pbi-agent", "1Password"] };
const ready = { supported: true, missing_permissions: [], host_app: "Terminal" };
const blocked = { ...ready, missing_permissions: ["Accessibility", "Screen Recording"] };

function renderSection(onSave = vi.fn().mockResolvedValue(undefined)) {
  renderWithProviders(<ComputerSettingsSection computer={computer} onSave={onSave} />);
  return onSave;
}

beforeEach(() => {
  vi.mocked(fetchComputerStatus).mockReset().mockResolvedValue(ready);
  vi.mocked(requestComputerPermissions).mockReset();
});

it("names the app that needs permission and shows the macOS dialogs", async () => {
  const user = userEvent.setup();
  vi.mocked(fetchComputerStatus).mockResolvedValue(blocked);
  vi.mocked(requestComputerPermissions).mockResolvedValue(ready);
  renderSection();

  expect(await screen.findByText(/not granted Accessibility and Screen Recording/)).toHaveTextContent(
    "turn on Terminal there",
  );
  await user.click(screen.getByRole("button", { name: "Show macOS dialogs" }));

  expect(await screen.findByText("Ready")).toBeInTheDocument();
  expect(requestComputerPermissions).toHaveBeenCalledOnce();
});

it("checks access again on request", async () => {
  const user = userEvent.setup();
  vi.mocked(fetchComputerStatus).mockRejectedValueOnce(new Error("The desktop helper could not start."));
  renderSection();

  expect(await screen.findByText("The desktop helper could not start.")).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Check again" }));

  expect(await screen.findByText("Ready")).toBeInTheDocument();
});

it("says when the system is not supported", async () => {
  vi.mocked(fetchComputerStatus).mockResolvedValue({ ...ready, supported: false });
  renderSection();

  expect(await screen.findByText("Computer use needs macOS or Windows.")).toBeInTheDocument();
});

it("saves full-screen control right away and blocked apps on request", async () => {
  const user = userEvent.setup();
  const onSave = renderSection();
  const save = screen.getByRole("button", { name: "Save Changes" });
  expect(save).toBeDisabled();

  await user.click(screen.getByRole("switch", { name: "Full-screen control" }));
  await waitFor(() =>
    expect(onSave.mock.calls.at(-1)?.[0]).toEqual({ ...computer, full_screen: false }),
  );

  const apps = screen.getByRole("textbox", { name: "Blocked apps" });
  expect(apps).toHaveValue("pbi-agent\n1Password");
  await user.type(apps, "\n\n  Messages ");
  await user.click(save);
  await waitFor(() =>
    expect(onSave.mock.calls.at(-1)?.[0]).toEqual({
      ...computer,
      blocked_apps: ["pbi-agent", "1Password", "Messages"],
    }),
  );
});

it("shows why saving failed", async () => {
  const user = userEvent.setup();
  renderSection(vi.fn().mockRejectedValue(new Error("Settings changed elsewhere.")));

  await user.click(screen.getByRole("switch", { name: "Full-screen control" }));

  expect(await screen.findByText("Settings changed elsewhere.")).toBeInTheDocument();
});
