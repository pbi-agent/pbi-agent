import { screen } from "@testing-library/react";
import { fetchHooks } from "../../api";
import type { HookView } from "../../types";
import { inFrench } from "../../test/language";
import { renderWithProviders } from "../../test/render";
import { HooksSettingsSection } from "./HooksSettingsSection";

vi.mock("../../api", () => ({
  fetchHooks: vi.fn(),
  trustHook: vi.fn(),
  enableHook: vi.fn(),
  disableHook: vi.fn(),
}));

const hook: HookView = {
  key: "a", event: "PreToolUse", matcher: null, command: "check.sh", source: "project",
  source_path: ".agents/hooks.json", status_message: null, timeout: 5, trust_status: "untrusted",
  current_hash: "abc", enabled: true, managed: false, runnable: false, diagnostics: [],
};

it("translates the trust status and matcher, and keeps unknown server values", async () => {
  vi.mocked(fetchHooks).mockResolvedValue({
    hooks: [hook, { ...hook, key: "b", matcher: "shell", trust_status: "quarantined" }],
    diagnostics: [],
    review_required_count: 1,
    trust_bypass_active: false,
  });
  renderWithProviders(<HooksSettingsSection />);
  expect(await screen.findByText("untrusted")).toBeVisible();
  expect(screen.getByText("Matches everything")).toBeVisible();
  await inFrench(() => {
    expect(screen.getByText("non approuvé")).toBeVisible();
    expect(screen.getByText("Correspondances : tout")).toBeVisible();
    expect(screen.getByText("Correspondances : shell")).toBeVisible();
    expect(screen.getByText("quarantined")).toBeVisible();
  });
});
