import userEvent from "@testing-library/user-event";
import { act, fireEvent, screen, within } from "@testing-library/react";
import { BoardStageEditorModal } from "./BoardStageEditorModal";
import { renderWithProviders } from "../../test/render";
import type { BoardStage, CommandView, ModelProfileView } from "../../types";

const stages: BoardStage[] = [
  {
    id: "backlog",
    name: "Backlog",
    position: 0,
    profile_id: null,
    command_id: null,
    auto_start: false,
  },
  {
    id: "done",
    name: "Done",
    position: 1,
    profile_id: null,
    command_id: null,
    auto_start: false,
  },
];

const profiles: ModelProfileView[] = [
  {
    id: "analysis",
    name: "Analysis",
    provider_id: "openai-main",
    provider: { id: "openai-main", name: "OpenAI Main", kind: "openai" },
    model: "gpt-5.4",
    sub_agent_model: null,
    reasoning_effort: "high",
    reasoning_mode: null,
    reasoning_summary: null,
    max_tokens: null,
    service_tier: null,
    allowed_tools: null,
    max_tool_workers: null,
    max_retries: null,
    compact_threshold: null,
    compact_tail_turns: 2,
    compact_preserve_recent_tokens: 8000,
    compact_tool_output_max_chars: 2000,
    is_active_default: true,
    resolved_runtime: {
      provider: "OpenAI",
      provider_id: "openai-main",
      profile_id: "analysis",
      model: "gpt-5.4",
      sub_agent_model: null,
      reasoning_effort: "high",
      max_tokens: 0,
      service_tier: null,
      allowed_tools: null,
      max_tool_workers: 1,
      max_retries: 1,
      compact_threshold: 1,
      compact_tail_turns: 2,
      compact_preserve_recent_tokens: 8000,
      compact_tool_output_max_chars: 2000,
      responses_url: "https://api.openai.com/v1/responses",
      generic_api_url: "https://api.openai.com/v1/chat/completions",
      supports_image_inputs: true,
    },
  },
];

const commands: CommandView[] = [
  {
    id: "plan",
    name: "Plan",
    slash_alias: "/plan",
    description: "Plan before coding",
    instructions: "Plan first",
    path: ".agents/commands/plan.md",
    model_profile_id: null,
    allowed_tools: null,
    skills: null,
    sub_agents: null,
  },
];

async function pressEnter(element: HTMLElement) {
  await act(async () => {
    fireEvent.keyDown(element, { key: "Enter" });
    // Radix defers select focus and selection updates to a microtask.
    await Promise.resolve();
  });
}

async function selectRadixOption(
  control: HTMLElement,
  optionName: string,
) {
  await pressEnter(control);
  const listbox = await screen.findByRole("listbox");
  const option = within(listbox).getByRole("option", { name: optionName });
  await pressEnter(option);
}

describe("BoardStageEditorModal", () => {
  it("inserts a new stage before Done when requested and submits edited values", async () => {
    const user = userEvent.setup();
    const onSave = vi.fn().mockResolvedValue(undefined);

    renderWithProviders(
      <BoardStageEditorModal
        stages={stages}
        profiles={profiles}
        commands={commands}
        startWithNewStage
        isSaving={false}
        onSave={onSave}
        onClose={() => {}}
      />,
    );

    const stageNameInput = screen.getAllByRole("textbox").find(
      (textbox) => !textbox.hasAttribute("disabled"),
    );
    if (!stageNameInput) {
      throw new Error("Expected an editable stage name input.");
    }
    await user.type(stageNameInput, "Implement");

    const selects = screen.getAllByRole("combobox").filter(
      (combobox) => !combobox.hasAttribute("disabled"),
    );
    const [profileSelect, commandSelect] = selects;
    if (!profileSelect || !commandSelect) {
      throw new Error("Expected editable profile and command selects.");
    }
    await selectRadixOption(profileSelect, "Analysis");
    await selectRadixOption(commandSelect, "Plan (/plan)");
    const editableToggle = screen.getAllByRole("switch").find((toggle) => !toggle.hasAttribute("disabled"));
    if (!editableToggle) {
      throw new Error("Expected an editable auto-start toggle.");
    }
    await user.click(editableToggle);
    await user.click(screen.getByRole("button", { name: "Save Board" }));

    expect(onSave).toHaveBeenCalledWith([
      {
        id: "backlog",
        name: "Backlog",
        profile_id: "",
        command_id: "",
        auto_start: false,
      },
      {
        id: "",
        name: "Implement",
        profile_id: "analysis",
        command_id: "plan",
        auto_start: true,
      },
      {
        id: "done",
        name: "Done",
        profile_id: "",
        command_id: "",
        auto_start: false,
      },
    ]);
  });
});
