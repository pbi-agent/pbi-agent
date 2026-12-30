import userEvent from "@testing-library/user-event";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { createRef, useState } from "react";
import { Composer, type ComposerHandle } from "./Composer";
import { SessionActionsContext } from "./sessionActions";
import { SessionWelcome } from "./SessionWelcome";
import { searchFileMentions, searchMentions, searchSkillMentions, searchSlashCommands } from "../../api";
import { renderWithProviders } from "../../test/render";
import { resetFileExistenceForTest } from "../../hooks/useFileExistence";
import { resetSkillCatalogForTest } from "../../hooks/useSkillCatalog";
import { PASTE_SNIPPET_LIMIT_STORAGE_KEY } from "../../lib/pasteSnippets";

const createWavRecorderMock = vi.hoisted(() => vi.fn());
const recorderStopMock = vi.hoisted(() => vi.fn());
const recorderCancelMock = vi.hoisted(() => vi.fn());
const recorderFrequencyMock = vi.hoisted(() => vi.fn());
const FILE_INDEX_METADATA = {
  index_generation: "test-generation",
  index_revision: 1,
  truncated: false,
  search_approximated: false,
} as const;

vi.mock("../../lib/audioRecorder", () => ({
  createWavRecorder: createWavRecorderMock,
}));

vi.mock("../../api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api")>();
  return {
    ...actual,
    searchFileMentions: vi.fn(),
    searchMentions: vi.fn(),
    searchSkillMentions: vi.fn(),
    searchSlashCommands: vi.fn(),
  };
});

function renderComposer(
  overrides: Partial<React.ComponentProps<typeof Composer>> = {},
) {
  const onSubmit = vi.fn().mockResolvedValue(undefined);
  const onTranscribeDictation = vi.fn().mockResolvedValue("transcribed text");
  const onEnhancePrompt = vi.fn().mockResolvedValue("enhanced prompt");
  const renderResult = renderWithProviders(
    <Composer
      inputEnabled
      sessionEnded={false}
      liveSessionId="live-1"
      supportsImageInputs
      interactiveMode={false}
      isSubmitting={false}
      onSubmit={onSubmit}
      dictationAvailable
      dictationUnavailableReason={null}
      onTranscribeDictation={onTranscribeDictation}
      onEnhancePrompt={onEnhancePrompt}
      {...overrides}
    />,
  );
  return { onSubmit, onTranscribeDictation, onEnhancePrompt, ...renderResult };
}

function renderSubmittingComposer(allowFollowUp = false) {
  let resolveSubmit: (() => void) | null = null;
  type SubmitPayload = { text: string; images: File[] };
  const onSubmit: ReturnType<typeof vi.fn<(payload: SubmitPayload) => Promise<void>>> =
    vi.fn(
      () => new Promise<void>((resolve) => {
        resolveSubmit = resolve;
      }),
    );

  function Harness() {
    const [isSubmitting, setIsSubmitting] = useState(false);
    const [processing, setProcessing] = useState(false);
    return (
      <Composer
        isProcessing={processing}
        inputEnabled={!processing}
        canQueueFollowUp={allowFollowUp}
        sessionEnded={false}
        liveSessionId="live-1"
        supportsImageInputs
        interactiveMode={false}
        isSubmitting={isSubmitting}
        onSubmit={async (payload) => {
          setIsSubmitting(true);
          try {
            await onSubmit(payload);
            setProcessing(allowFollowUp);
          } finally {
            setIsSubmitting(false);
          }
        }}
      />
    );
  }

  renderWithProviders(<Harness />);
  return {
    onSubmit,
    resolveSubmit: () => resolveSubmit?.(),
  };
}

type InputPrototypeWithPicker = typeof HTMLInputElement.prototype & {
  showPicker: (() => void) | undefined;
};

const inputPrototype: InputPrototypeWithPicker = HTMLInputElement.prototype;

describe("Composer", () => {
  beforeEach(() => {
    resetFileExistenceForTest();
    resetSkillCatalogForTest();
    vi.useRealTimers();
    vi.spyOn(window, "requestAnimationFrame").mockImplementation((callback) => {
      callback(0);
      return 0;
    });
    vi.spyOn(window, "cancelAnimationFrame").mockImplementation(() => undefined);
    if (!URL.createObjectURL) {
      URL.createObjectURL = () => "blob:preview";
    }
    if (!URL.revokeObjectURL) {
      URL.revokeObjectURL = () => undefined;
    }
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:preview");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => undefined);
    createWavRecorderMock.mockReset();
    recorderStopMock.mockReset();
    recorderCancelMock.mockReset();
    recorderFrequencyMock.mockReset();
    recorderStopMock.mockResolvedValue(
      new File(["RIFF"], "dictation.wav", { type: "audio/wav" }),
    );
    recorderCancelMock.mockResolvedValue(undefined);
    recorderFrequencyMock.mockReturnValue(new Uint8Array(0));
    createWavRecorderMock.mockResolvedValue({
      stop: recorderStopMock,
      cancel: recorderCancelMock,
      getFrequencyData: recorderFrequencyMock,
    });
    vi.mocked(searchFileMentions).mockResolvedValue({
      ...FILE_INDEX_METADATA,
      items: [],
      scan_status: "ready",
      is_stale: false,
      file_count: 0,
      error: null,
    });
    vi.mocked(searchMentions).mockResolvedValue({
      ...FILE_INDEX_METADATA,
      items: [],
      scan_status: "ready",
      is_stale: false,
      file_count: 0,
      error: null,
    });
    vi.mocked(searchSkillMentions).mockResolvedValue({ items: [] });
    vi.mocked(searchSlashCommands).mockResolvedValue([]);
  });

  it("collapses after a resize between submission and the empty draft commit", async () => {
    let resize!: () => void;
    vi.stubGlobal("ResizeObserver", class extends ResizeObserver {
      constructor(private callback: ResizeObserverCallback) { super(callback); }
      override observe(target: Element) {
        if (target instanceof HTMLTextAreaElement) resize = () => this.callback([], this);
      }
    });
    try {
      const { onSubmit } = renderComposer();
      const input = screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Message" });
      Object.defineProperty(input, "scrollHeight", { get: () => input.value ? 78 : 36 });
      fireEvent.change(input, { target: { value: "one\ntwo\nthree" } });
      expect(input.style.height).toBe("78px");
      await act(async () => {
        fireEvent.keyDown(input, { key: "Enter" });
        await onSubmit.mock.results[0].value;
        Object.defineProperty(input, "clientWidth", { value: 500 });
        resize();
      });
      expect(input).toHaveValue("");
      expect(input.style.height).toBe("auto");
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("inserts welcome suggestions without sending or converting a draft into a command", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn();
    const ref = createRef<ComposerHandle>();
    renderWithProviders(
      <SessionActionsContext.Provider value={{ suggest: text => ref.current?.suggest(text), reply: vi.fn() }}>
        <SessionWelcome />
        <Composer ref={ref} inputEnabled canCreateSession sessionEnded={false} liveSessionId={null}
          supportsImageInputs interactiveMode={false} isSubmitting={false} onSubmit={onSubmit} />
      </SessionActionsContext.Provider>,
    );
    const input = screen.getByRole("textbox", { name: "Message" });
    await user.click(screen.getByRole("button", { name: /Review changes/ }));
    await waitFor(() => expect(input).toHaveFocus());
    expect(input).toHaveValue("Review the current changes for bugs and missing tests.");
    await user.click(screen.getByRole("button", { name: /Shell/ }));
    expect(input).toHaveValue("Review the current changes for bugs and missing tests.");
    await user.clear(input);
    await user.click(screen.getByRole("button", { name: /Skill/ }));
    expect(input).toHaveValue("$");
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("opens the native file picker directly from the plus button", async () => {
    const user = userEvent.setup();
    const showPicker = vi.fn();
    const originalShowPicker = inputPrototype.showPicker;
    inputPrototype.showPicker = showPicker;

    try {
      const { container } = renderComposer();
      const input = container.querySelector<HTMLInputElement>(
        'input[name="file-upload"]',
      );
      expect(input?.accept).toBe("");

      await user.click(screen.getByRole("button", { name: "Attach files" }));
      expect(screen.queryByRole("menu")).not.toBeInTheDocument();

      await waitFor(() => expect(showPicker).toHaveBeenCalledTimes(1));
    } finally {
      if (originalShowPicker) {
        inputPrototype.showPicker = originalShowPicker;
      } else {
        Reflect.deleteProperty(inputPrototype, "showPicker");
      }
    }
  });

  it("uses native text for plain drafts and aligns the highlight layer while scrolling", () => {
    renderComposer();
    const input = screen.getByRole("textbox");
    const draft = "line\n".repeat(15);
    fireEvent.change(input, { target: { value: draft } });
    expect(input.parentElement).not.toHaveClass("[&_textarea]:text-transparent");

    Object.defineProperties(input, { offsetWidth: { value: 500 }, clientWidth: { value: 484 } });
    fireEvent.change(input, { target: { value: `/help\n${draft}` } });
    expect(input.parentElement).toHaveClass("[&_textarea]:text-transparent");
    const mirror = input.previousElementSibling;
    expect(mirror).toHaveAttribute("data-component", "composer-highlights");
    expect(mirror?.textContent).toBe(`/help\n${draft}\u200b`);
    expect(mirror).toHaveStyle({ right: "16px" });
    fireEvent.scroll(input, { target: { scrollTop: 100 } });
    expect(mirror?.scrollTop).toBe(100);

    fireEvent.change(input, { target: { value: draft } });
    expect(input.parentElement).not.toHaveClass("[&_textarea]:text-transparent");
    expect(mirror).not.toBeInTheDocument();
  });

  it("highlights file and skill tags inside the message input only after validation", async () => {
    vi.mocked(searchSkillMentions).mockResolvedValue({
      items: [{ name: "compress", description: "Compress", path: ".agents/skills/compress/SKILL.md" }],
    });
    vi.mocked(searchFileMentions).mockResolvedValue({
      ...FILE_INDEX_METADATA,
      items: [{ path: "src/main.py", kind: "file" }],
      scan_status: "ready",
      is_stale: false,
      file_count: 1,
      error: null,
    });
    const user = userEvent.setup();
    const { container } = renderComposer();

    const message = "/commit @src/main.py  $compress";
    await user.type(screen.getByRole("textbox", { name: "Message" }), message);

    await waitFor(() => {
      expect(container.querySelector('[data-highlight="skill"]')).toHaveTextContent(
        "$compress",
      );
    });
    await waitFor(() => {
      expect(container.querySelector('[data-highlight="mention"]')).toHaveTextContent(
        "@src/main.py",
      );
    });
    const tokens = Array.from(container.querySelectorAll("[data-highlight]"));
    expect(tokens.map(token => token.className)).toEqual([
      "text-usage-emerald", "text-usage-blue", "text-usage-violet",
    ]);
    expect(tokens[0].parentElement?.textContent).toBe(message);
  });

  it.each(["please /commit", "/src/main.py", "// comment"])("keeps non-command %s plain", (value) => {
    const { container } = renderComposer();
    fireEvent.change(screen.getByRole("textbox"), { target: { value } });
    expect(container.querySelector('[data-highlight="command"]')).toBeNull();
  });

  it("keeps unknown file and skill tags plain", async () => {
    vi.mocked(searchSkillMentions).mockResolvedValue({
      items: [{ name: "compress", description: "Compress", path: ".agents/skills/compress/SKILL.md" }],
    });
    vi.mocked(searchFileMentions).mockResolvedValue({
      ...FILE_INDEX_METADATA,
      items: [],
      scan_status: "ready",
      is_stale: false,
      file_count: 0,
      error: null,
    });
    const user = userEvent.setup();
    const { container } = renderComposer();

    await user.type(screen.getByRole("textbox", { name: "Message" }), "Use @made/up/path.py with $notaskill");

    await waitFor(() => expect(searchFileMentions).toHaveBeenCalled());
    expect(container.querySelector('[data-highlight="mention"]')).not.toBeInTheDocument();
    expect(container.querySelector('[data-highlight="skill"]')).not.toBeInTheDocument();
  });

  it("colors only the shell command, not shell arguments", async () => {
    vi.mocked(searchSkillMentions).mockResolvedValue({
      items: [{ name: "HOME", description: "Home", path: ".agents/skills/HOME/SKILL.md" }],
    });
    vi.mocked(searchFileMentions).mockResolvedValue({
      ...FILE_INDEX_METADATA,
      items: [{ path: "src/x.py", kind: "file" }],
      scan_status: "ready",
      is_stale: false,
      file_count: 1,
      error: null,
    });
    const user = userEvent.setup();
    const { container } = renderComposer();

    await user.type(screen.getByRole("textbox", { name: "Message" }), "!ls $HOME @src/x.py");

    expect(container.querySelectorAll("[data-highlight]")).toHaveLength(1);
    const shell = container.querySelector('[data-highlight="shell"]');
    expect(shell).toHaveTextContent("!ls");
    expect(shell).toHaveClass("text-usage-amber");
    expect(searchFileMentions).not.toHaveBeenCalledWith(null, "src/x.py", expect.anything(), expect.anything());
  });

  it("enables message and image controls for lazy-created sessions", () => {
    renderComposer({
      liveSessionId: null,
      canCreateSession: true,
    });

    expect(screen.getByRole("textbox", { name: "Message" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Attach files" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Start dictation" })).toBeEnabled();
  });

  it("keeps unsent text when the composer is unmounted and mounted again", async () => {
    const user = userEvent.setup();
    const first = renderComposer();
    await user.type(screen.getByRole("textbox", { name: "Message" }), "half written");
    first.unmount();

    renderComposer();

    expect(screen.getByRole("textbox", { name: "Message" })).toHaveValue("half written");
  });

  it("keeps sub-agent drafts separate from the parent and sibling calls", async () => {
    const user = userEvent.setup();
    const message = () => screen.getByRole("textbox", { name: "Message" });
    const parent = renderComposer();
    await user.type(message(), "parent");
    parent.unmount();
    const child = renderComposer({ draftKey: "sa_abc.one" });
    expect(message()).toHaveValue("");
    await user.type(message(), "child");
    child.unmount();
    const sibling = renderComposer({ draftKey: "sa_abc.two" });
    expect(message()).toHaveValue("");
    sibling.unmount();
    renderComposer();
    expect(message()).toHaveValue("parent");
  });

  it("does not bring back a sent message after a remount", async () => {
    const user = userEvent.setup();
    const first = renderComposer();
    await user.type(screen.getByRole("textbox", { name: "Message" }), "send me");
    await user.click(screen.getByRole("button", { name: "Send message" }));
    await waitFor(() => expect(screen.getByRole("textbox", { name: "Message" })).toHaveValue(""));
    expect(screen.getByRole("textbox", { name: "Message" })).toHaveFocus();
    first.unmount();

    renderComposer();

    expect(screen.getByRole("textbox", { name: "Message" })).toHaveValue("");
  });

  it("shows dictation for an empty composer and send for non-empty text", async () => {
    const user = userEvent.setup();
    renderComposer();

    expect(screen.getByRole("button", { name: "Start dictation" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Send message" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Enhance prompt" })).not.toBeInTheDocument();

    await user.type(screen.getByRole("textbox", { name: "Message" }), "review this");

    expect(screen.getByRole("button", { name: "Enhance prompt" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Send message" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Start dictation" })).not.toBeInTheDocument();
  });

  it("keeps keyboard and click focus aligned with the composer layout", async () => {
    const user = userEvent.setup();
    renderComposer();
    const textbox = screen.getByRole("textbox", { name: "Message" });
    const actions = screen.getByRole("group", { name: "Message actions" });
    expect(textbox.compareDocumentPosition(actions) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    for (const space of [actions, screen.getByRole("button", { name: "Attach files" }).parentElement!]) {
      textbox.blur();
      await user.click(space);
      expect(textbox).toHaveFocus();
    }
    await user.keyboard("Review");
    await user.tab();
    expect(screen.getByRole("button", { name: "Attach files" })).toHaveFocus();
    await user.tab();
    expect(actions.contains(document.activeElement)).toBe(true);
    expect(within(actions).getByRole("button", { name: "Send message" })).toBeEnabled();
  });

  it("shows what the prompt is up to in its glyph", async () => {
    const user = userEvent.setup();
    const { unmount } = renderComposer();
    const glyph = () => document.querySelector("[data-prompt-glyph]");
    expect(glyph()).not.toBeInTheDocument();
    await user.type(screen.getByRole("textbox", { name: "Message" }), "!ls");
    expect(glyph()).toHaveAttribute("data-prompt-glyph", "shell");
    unmount();
    renderComposer({ inputEnabled: false, isProcessing: true });
    expect(glyph()).toHaveAttribute("data-prompt-glyph", "working");
  });

  it("lets the user type right after choosing a file", async () => {
    const user = userEvent.setup();
    renderComposer();
    screen.getByRole("button", { name: "Attach files" }).focus();
    fireEvent.change(document.querySelector('input[name="file-upload"]')!, {
      target: { files: [new File(["binary"], "report.pdf")] },
    });
    expect(screen.getByText("report.pdf")).toBeInTheDocument();
    await user.keyboard("Summarize this");
    expect(screen.getByRole("textbox", { name: "Message" })).toHaveValue("Summarize this");
  });

  it("returns focus to the message after removing the last attachment", async () => {
    const user = userEvent.setup();
    const { onSubmit } = renderComposer();
    await user.upload(document.querySelector('input[name="file-upload"]')!,
      new File(["binary"], "diagram.png", { type: "image/png" }));
    const header = screen.getByRole("group", { name: "Message attachments" });
    expect(header).toHaveAttribute("data-align", "block-start");
    await user.click(within(header).getByRole("button", { name: "Remove diagram.png" }));
    expect(header).not.toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Message" })).toHaveFocus();
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("previews pending images without submitting or removing them", async () => {
    const user = userEvent.setup();
    const { onSubmit } = renderComposer();
    const files = ["first.png", "second.png"].map((name) => new File(["binary"], name, { type: "image/png" }));
    await user.upload(document.querySelector('input[name="file-upload"]')!, files);
    await user.click(screen.getByRole("button", { name: "Preview second.png" }));
    const dialog = screen.getByRole("dialog", { name: "second.png" });
    await user.keyboard("+");
    expect(dialog).toHaveTextContent("150%");
    await user.keyboard("{ArrowRight}");
    expect(dialog).toHaveAccessibleName("first.png");
    expect(dialog).toHaveTextContent("100%");
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByText("2 files attached")).toBeInTheDocument();
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("keeps the mic for empty image attachments and does not submit image-only input", async () => {
    const user = userEvent.setup();
    const { onSubmit } = renderComposer();
    const image = new File(["binary"], "diagram.png", { type: "image/png" });
    const textbox = screen.getByRole("textbox", { name: "Message" });

    await user.upload(document.querySelector('input[name="file-upload"]')!, image);

    const status = screen.getByText("1 file attached");
    expect(screen.getByText("diagram.png")).toAppearBefore(status);
    expect(status).toAppearBefore(textbox);
    expect(screen.getByRole("button", { name: "Start dictation" })).toBeInTheDocument();

    fireEvent.keyDown(textbox, { key: "Enter" });

    expect(onSubmit).not.toHaveBeenCalled();
    expect(screen.getByText("diagram.png")).toBeInTheDocument();
  });

  it("records, transcribes, inserts text without submitting, and preserves attachments", async () => {
    const user = userEvent.setup();
    let resolveTranscription: ((value: string) => void) | undefined;
    const onTranscribeDictation = vi.fn(
      () => new Promise<string>((resolve) => {
        resolveTranscription = resolve;
      }),
    );
    const { onSubmit } = renderComposer({ onTranscribeDictation });
    const image = new File(["binary"], "diagram.png", { type: "image/png" });

    await user.upload(document.querySelector('input[name="file-upload"]')!, image);
    await user.click(screen.getByRole("button", { name: "Start dictation" }));

    expect(await screen.findByRole("button", { name: "Stop dictation recording" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(createWavRecorderMock).toHaveBeenCalledTimes(1);

    expect(screen.queryByRole("textbox", { name: "Message" })).not.toBeInTheDocument();
    expect(screen.getByRole("img", { name: /Recording audio/ })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Stop dictation recording" }));

    expect(screen.queryByRole("img", { name: /Recording audio/ })).not.toBeInTheDocument();

    expect(await screen.findByRole("button", { name: "Transcribing dictation" })).toBeDisabled();
    expect(recorderStopMock).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(onTranscribeDictation).toHaveBeenCalledTimes(1));
    act(() => {
      resolveTranscription?.("dictated request");
    });

    await waitFor(() => {
      expect(screen.getByRole("textbox", { name: "Message" })).toHaveValue("dictated request");
    });
    expect(screen.getByRole("textbox", { name: "Message" })).toHaveFocus();
    expect(screen.getByText("diagram.png")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Send message" })).toBeInTheDocument();
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("handles background shortcuts but leaves other inputs and dialogs alone", async () => {
    renderComposer();
    const shortcut = { key: " ", code: "Space", ctrlKey: true, shiftKey: true };
    const other = document.body.appendChild(document.createElement("input"));
    expect(fireEvent.keyDown(other, shortcut)).toBe(true);
    other.remove();
    const dialog = document.body.appendChild(document.createElement("dialog"));
    dialog.open = true;
    expect(fireEvent.keyDown(document.body, shortcut)).toBe(true);
    dialog.remove();
    expect(createWavRecorderMock).not.toHaveBeenCalled();

    expect(fireEvent.keyDown(document.body, shortcut)).toBe(false);
    expect(await screen.findByRole("button", { name: "Stop dictation recording" })).toBeEnabled();
    expect(createWavRecorderMock).toHaveBeenCalledTimes(1);
  });

  it.each([
    { key: "E", code: "KeyE" },
    { key: " ", code: "Space" },
  ])("toggles dictation with Ctrl+Shift+$code from the composer", async ({ key, code }) => {
    renderComposer();

    const textbox = screen.getByRole("textbox", { name: "Message" });
    textbox.focus();
    expect(fireEvent.keyDown(textbox, { key: " ", code: "Space", ctrlKey: true })).toBe(true);
    expect(createWavRecorderMock).not.toHaveBeenCalled();
    fireEvent.keyDown(textbox, { key, code, ctrlKey: true, shiftKey: true });

    expect(await screen.findByRole("button", { name: "Stop dictation recording" })).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "Message" })).not.toBeInTheDocument();

    fireEvent.keyDown(document.body, { key, code, ctrlKey: true, shiftKey: true });

    await waitFor(() => expect(recorderStopMock).toHaveBeenCalledTimes(1));
    await waitFor(() => {
      expect(screen.getByRole("textbox", { name: "Message" })).toHaveValue("transcribed text");
    });
  });

  it.each([
    { key: "E", code: "KeyE" },
    { key: " ", code: "Space" },
  ])("enhances non-empty prompt text with Ctrl+Shift+$code without submitting", async ({ key, code }) => {
    const user = userEvent.setup();
    const onEnhancePrompt = vi.fn().mockResolvedValue("Please review this.");
    const { onSubmit } = renderComposer({ onEnhancePrompt });

    const textbox = screen.getByRole("textbox", { name: "Message" });
    await user.type(textbox, "please review ths");
    expect(fireEvent.keyDown(textbox, { key: " ", code: "Space", ctrlKey: true })).toBe(true);
    expect(onEnhancePrompt).not.toHaveBeenCalled();
    fireEvent.keyDown(textbox, { key, code, ctrlKey: true, shiftKey: true });

    await waitFor(() => {
      expect(onEnhancePrompt).toHaveBeenCalledWith("please review ths");
    });
    await waitFor(() => {
      expect(textbox).toHaveValue("Please review this.");
    });
    expect(createWavRecorderMock).not.toHaveBeenCalled();
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("does not enhance empty, slash, or shell drafts with Ctrl+Shift+Space", async () => {
    const user = userEvent.setup();
    const onEnhancePrompt = vi.fn().mockResolvedValue("enhanced");
    renderComposer({ dictationAvailable: false, onEnhancePrompt });

    const textbox = screen.getByRole("textbox", { name: "Message" });
    textbox.focus();
    fireEvent.keyDown(textbox, { key: " ", code: "Space", ctrlKey: true, shiftKey: true });
    expect(onEnhancePrompt).not.toHaveBeenCalled();

    await user.type(textbox, "/plan");
    fireEvent.keyDown(textbox, { key: " ", code: "Space", ctrlKey: true, shiftKey: true });
    expect(onEnhancePrompt).not.toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: "Enhance prompt" })).not.toBeInTheDocument();

    await user.clear(textbox);
    await user.type(textbox, "!pwd");
    fireEvent.keyDown(textbox, { key: " ", code: "Space", ctrlKey: true, shiftKey: true });
    expect(onEnhancePrompt).not.toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: "Enhance prompt" })).not.toBeInTheDocument();
  });

  it("shows prompt enhancement loading and error states without changing the draft", async () => {
    const user = userEvent.setup();
    let resolveEnhancement: ((value: string) => void) | undefined;
    const onEnhancePrompt = vi.fn(
      () => new Promise<string>((resolve) => {
        resolveEnhancement = resolve;
      }),
    );
    const { rerender } = renderComposer({ onEnhancePrompt });

    const textbox = screen.getByRole("textbox", { name: "Message" });
    await user.type(textbox, "make this clearer");
    await user.click(screen.getByRole("button", { name: "Enhance prompt" }));

    expect(textbox).toBeDisabled();
    expect(textbox.closest("[data-composer-input-row]")).toHaveAttribute(
      "data-processing",
    );
    expect(screen.getByText("Enhancing prompt")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Attach files" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Enhancing prompt" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Send message" })).toBeDisabled();

    act(() => {
      resolveEnhancement?.("Make this clearer.");
    });
    await waitFor(() => {
      expect(textbox).toHaveValue("Make this clearer.");
    });
    await waitFor(() => expect(textbox).toBeEnabled());

    const rejectingEnhance = vi.fn().mockRejectedValue(new Error("Enhancement failed"));
    rerender(
      <Composer
        inputEnabled
        sessionEnded={false}
        liveSessionId="live-1"
        supportsImageInputs
        interactiveMode={false}
        isSubmitting={false}
        onSubmit={vi.fn().mockResolvedValue(undefined)}
        dictationAvailable
        dictationUnavailableReason={null}
        onTranscribeDictation={vi.fn().mockResolvedValue("transcribed text")}
        onEnhancePrompt={rejectingEnhance}
      />,
    );
    const rerenderedTextbox = screen.getByRole("textbox", { name: "Message" });
    await user.clear(rerenderedTextbox);
    await user.type(rerenderedTextbox, "keep original");
    await user.click(screen.getByRole("button", { name: "Enhance prompt" }));

    expect(await screen.findByText("Enhancement failed")).toBeInTheDocument();
    expect(rerenderedTextbox).toHaveValue("keep original");
    expect(screen.getByRole("button", { name: "Enhance prompt" })).toBeEnabled();
  });

  it("handles Ctrl+Shift+Space once when focus stays on the dictation button", async () => {
    const user = userEvent.setup();
    let resolveTranscription: ((value: string) => void) | undefined;
    const onTranscribeDictation = vi.fn(
      () => new Promise<string>((resolve) => {
        resolveTranscription = resolve;
      }),
    );
    renderComposer({ onTranscribeDictation });

    await user.click(screen.getByRole("button", { name: "Start dictation" }));
    const stopButton = await screen.findByRole("button", {
      name: "Stop dictation recording",
    });
    expect(stopButton).toHaveFocus();

    fireEvent.keyDown(stopButton, { key: " ", code: "Space", ctrlKey: true, shiftKey: true });

    expect(await screen.findByRole("button", { name: "Transcribing dictation" })).toBeDisabled();
    expect(recorderStopMock).toHaveBeenCalledTimes(1);
    expect(onTranscribeDictation).toHaveBeenCalledTimes(1);

    act(() => {
      resolveTranscription?.("button focus transcript");
    });
    await waitFor(() => {
      expect(screen.getByRole("textbox", { name: "Message" })).toHaveValue(
        "button focus transcript",
      );
    });
  });

  it("disables dictation with a Settings tooltip when no STT provider is available", async () => {
    const user = userEvent.setup();
    renderComposer({
      dictationAvailable: false,
      dictationUnavailableReason:
        "Choose a speech-to-text provider in Settings to use dictation.",
      onTranscribeDictation: vi.fn(),
    });

    const mic = screen.getByRole("button", { name: "Start dictation" });
    expect(mic).toBeDisabled();

    const tooltipTrigger = mic.closest("[data-input-tooltip-trigger]");
    expect(tooltipTrigger).not.toBeNull();
    await user.hover(tooltipTrigger!);

    expect(await screen.findByRole("tooltip")).toHaveTextContent(
      "Choose a speech-to-text provider in Settings to use dictation.",
    );
  });

  it("shows microphone permission errors without changing input or attachments", async () => {
    const user = userEvent.setup();
    createWavRecorderMock.mockRejectedValueOnce(
      new DOMException("Permission denied", "NotAllowedError"),
    );
    const { onSubmit } = renderComposer();
    const image = new File(["binary"], "diagram.png", { type: "image/png" });

    await user.upload(document.querySelector('input[name="file-upload"]')!, image);
    await user.click(screen.getByRole("button", { name: "Start dictation" }));

    expect(await screen.findByText("Microphone permission was denied.")).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Message" })).toHaveValue("");
    expect(screen.getByText("diagram.png")).toBeInTheDocument();
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it.each(["timeout", "typing"])("dismisses the no-speech notice on %s", async (trigger) => {
    vi.useFakeTimers();
    renderComposer({ onTranscribeDictation: vi.fn().mockResolvedValue("  ") });
    for (const name of ["Start dictation", "Stop dictation recording"]) {
      await act(async () => {
        fireEvent.click(screen.getByRole("button", { name }));
        await vi.advanceTimersByTimeAsync(0);
      });
    }
    expect(screen.getByText("No speech was detected.")).toBeInTheDocument();
    if (trigger === "timeout") {
      act(() => { vi.advanceTimersByTime(3000); });
    } else {
      fireEvent.change(screen.getByRole("textbox", { name: "Message" }), { target: { value: "Hi" } });
    }
    vi.useRealTimers();
    expect(screen.queryByText("No speech was detected.")).not.toBeInTheDocument();
  });

  it("shows transcription errors without changing input or attachments", async () => {
    const user = userEvent.setup();
    const onTranscribeDictation = vi.fn().mockRejectedValue(new Error("STT provider failed"));
    renderComposer({ onTranscribeDictation });
    const image = new File(["binary"], "diagram.png", { type: "image/png" });

    await user.upload(document.querySelector('input[name="file-upload"]')!, image);
    await user.click(screen.getByRole("button", { name: "Start dictation" }));
    await user.click(await screen.findByRole("button", { name: "Stop dictation recording" }));

    expect(await screen.findByText("STT provider failed")).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Message" })).toHaveValue("");
    expect(screen.getByText("diagram.png")).toBeInTheDocument();
  });

  describe("input surface states", () => {
    const inputGroupOf = (element: HTMLElement) =>
      element.closest('[data-composer-input-row]')?.querySelector('[data-slot="input-group"]');

    it("keeps the enabled composer active when only the mic is disabled", () => {
      renderComposer({
        dictationAvailable: false,
        dictationUnavailableReason: "Choose a speech-to-text provider in Settings to use dictation.",
      });

      const textbox = screen.getByRole("textbox", { name: "Message" });
      expect(textbox).toBeEnabled();
      expect(screen.getByRole("button", { name: "Start dictation" })).toBeDisabled();
      const group = inputGroupOf(textbox);
      expect(group).toHaveClass(
        "border-foreground/50",
        "bg-card",
        "shadow-sm",
        "hover:border-foreground/70",
        "has-[[data-slot=input-group-control]:focus-visible]:border-primary",
        "has-[[data-slot=input-group-control]:disabled]:opacity-50",
      );
      expect(group?.className).not.toMatch(/(^|\s)has-disabled:/);
    });

    it("drops the hover border in shell mode", async () => {
      const user = userEvent.setup();
      renderComposer();

      const textbox = screen.getByRole("textbox", { name: "Message" });
      await user.type(textbox, "!ls");

      expect(textbox.closest("[data-composer-input-row]")).toHaveAttribute("data-shell");
      expect(inputGroupOf(textbox)).not.toHaveClass("hover:border-foreground/70");
    });

    it("keeps the plain border in interactive mode", () => {
      renderComposer({ interactiveMode: true });

      const textbox = screen.getByRole("textbox", { name: "Message" });
      expect(textbox.closest("[data-composer-input-row]")).toHaveAttribute("data-interactive");
      expect(inputGroupOf(textbox)).toHaveClass("hover:border-foreground/70");
    });

    it("drops the hover border while recording", async () => {
      renderComposer();

      const textbox = screen.getByRole("textbox", { name: "Message" });
      textbox.focus();
      fireEvent.keyDown(textbox, { key: " ", code: "Space", ctrlKey: true, shiftKey: true });

      const stop = await screen.findByRole("button", { name: "Stop dictation recording" });
      const row = stop.closest("[data-composer-input-row]");
      expect(row).toHaveAttribute("data-recording");
      expect(row?.querySelector('[data-slot="input-group"]')).not.toHaveClass(
        "hover:border-foreground/70",
      );
    });

    it("uses a stronger processing border and no hover border while processing", () => {
      renderComposer({ inputEnabled: false, isProcessing: true });

      const textbox = screen.getByRole("textbox", { name: "Message" });
      const row = textbox.closest("[data-composer-input-row]");
      expect(row).toHaveAttribute("data-processing");
      expect(row).toHaveClass("*:data-[slot=input-group]:border-primary/70");
      expect(row).not.toHaveClass("*:data-[slot=input-group]:border-primary/40");
      expect(inputGroupOf(textbox)).not.toHaveClass("hover:border-foreground/70");
    });

    it("shows the shell border in interactive mode too", async () => {
      const user = userEvent.setup();
      renderComposer({ interactiveMode: true });

      const textbox = screen.getByRole("textbox", { name: "Message" });
      await user.type(textbox, "!ls");

      const row = textbox.closest("[data-composer-input-row]");
      expect(row).toHaveAttribute("data-shell");
      expect(row).toHaveClass("*:data-[slot=input-group]:border-chart-4");
    });

    it("disables the textbox and drops the hover border for an ended session", () => {
      renderComposer({ sessionEnded: true });

      const textbox = screen.getByRole("textbox", { name: "Message" });
      expect(textbox).toBeDisabled();
      expect(inputGroupOf(textbox)).not.toHaveClass("hover:border-foreground/70");
    });
  });

  it("recalls the latest input history item with ArrowUp in an empty focused textbox", () => {
    renderComposer({ inputHistory: ["first request", "latest request"] });
    const textbox = screen.getByRole("textbox", { name: "Message" });

    textbox.focus();
    fireEvent.keyDown(textbox, { key: "ArrowUp" });

    expect(textbox).toHaveValue("latest request");
    expect((textbox as HTMLTextAreaElement).selectionStart).toBe("latest request".length);
    expect((textbox as HTMLTextAreaElement).selectionEnd).toBe("latest request".length);
  });

  it("walks older history with repeated ArrowUp and stops at the oldest input", () => {
    renderComposer({ inputHistory: ["oldest", "middle", "latest"] });
    const textbox = screen.getByRole("textbox", { name: "Message" });

    textbox.focus();
    fireEvent.keyDown(textbox, { key: "ArrowUp" });
    expect(textbox).toHaveValue("latest");
    fireEvent.keyDown(textbox, { key: "ArrowUp" });
    expect(textbox).toHaveValue("middle");
    fireEvent.keyDown(textbox, { key: "ArrowUp" });
    expect(textbox).toHaveValue("oldest");
    fireEvent.keyDown(textbox, { key: "ArrowUp" });
    expect(textbox).toHaveValue("oldest");
  });

  it("moves newer with ArrowDown and restores the pre-history draft", async () => {
    const user = userEvent.setup();
    renderComposer({ inputHistory: ["oldest", "latest"] });
    const textbox = screen.getByRole("textbox", { name: "Message" });

    await user.type(textbox, "draft text");
    fireEvent.keyDown(textbox, { key: "ArrowUp" });
    expect(textbox).toHaveValue("latest");
    fireEvent.keyDown(textbox, { key: "ArrowUp" });
    expect(textbox).toHaveValue("oldest");
    fireEvent.keyDown(textbox, { key: "ArrowDown" });
    expect(textbox).toHaveValue("latest");
    fireEvent.keyDown(textbox, { key: "ArrowDown" });
    expect(textbox).toHaveValue("draft text");
  });

  it("restores the draft and exits history browsing when input history changes", async () => {
    const user = userEvent.setup();
    const { onSubmit, rerender } = renderComposer({ inputHistory: ["old history"] });
    const textbox = screen.getByRole("textbox", { name: "Message" });

    await user.type(textbox, "draft text");
    fireEvent.keyDown(textbox, { key: "ArrowUp" });
    expect(textbox).toHaveValue("old history");

    rerender(
      <Composer
        inputEnabled
        sessionEnded={false}
        liveSessionId="live-1"
        supportsImageInputs
        interactiveMode={false}
        isSubmitting={false}
        onSubmit={onSubmit}
        inputHistory={["different history"]}
      />,
    );

    await waitFor(() => expect(textbox).toHaveValue("draft text"));
    fireEvent.keyDown(textbox, { key: "ArrowDown" });
    expect(textbox).toHaveValue("draft text");
  });

  it("keeps ArrowUp reserved for completion navigation when suggestions are open", async () => {
    const user = userEvent.setup();
    vi.mocked(searchSkillMentions).mockResolvedValue({
      items: [{ name: "writer", description: "Write prose", path: ".agents/skills/writer/SKILL.md" }],
    });
    renderComposer({ inputHistory: ["latest request"] });
    const textbox = screen.getByRole("textbox", { name: "Message" });

    await user.type(textbox, "$w");
    expect(await screen.findByRole("listbox", { name: "Skill suggestions" })).toBeInTheDocument();
    fireEvent.keyDown(textbox, { key: "ArrowUp" });

    expect(textbox).toHaveValue("$w");
  });

  it("marks disabled skill suggestions", async () => {
    const user = userEvent.setup();
    vi.mocked(searchSkillMentions).mockResolvedValue({
      items: [
        {
          name: "writer",
          description: "Write prose",
          path: ".agents/skills/writer/SKILL.md",
          enabled: false,
        },
      ],
    });
    renderComposer();

    await user.type(screen.getByRole("textbox", { name: "Message" }), "$w");

    expect(await screen.findByText("disabled skill")).toBeInTheDocument();
  });

  it("shows globally ranked file and agent suggestions with disabled tags", async () => {
    const user = userEvent.setup();
    vi.mocked(searchMentions).mockResolvedValue({
      ...FILE_INDEX_METADATA,
      items: [
        { path: "code-reviewer-notes.md", kind: "file" },
        {
          kind: "agent",
          name: "code-reviewer",
          description: "Review code changes",
          path: ".agents/agents/code-reviewer.md",
          enabled: false,
        },
      ],
      scan_status: "ready",
      is_stale: false,
      file_count: 1,
      error: null,
    });
    renderComposer();

    const textbox = screen.getByRole("textbox", { name: "Message" });
    await user.type(textbox, "@code");

    expect(
      await screen.findByRole("listbox", {
        name: "Workspace file and agent suggestions",
      }),
    ).toBeInTheDocument();
    expect(await screen.findByText("@code-reviewer (agent)")).toBeInTheDocument();
    expect(screen.getByText("disabled agent")).toBeInTheDocument();
    expect(screen.getByText("@code-reviewer-notes.md")).toBeInTheDocument();

    await user.keyboard("{Enter}");
    expect(textbox).toHaveValue("@code-reviewer-notes.md ");
  });

  it("inserts a highlighted skill tag when a skill file is tagged", async () => {
    const user = userEvent.setup();
    vi.mocked(searchSkillMentions).mockResolvedValue({
      items: [
        {
          name: "browser-use",
          description: "Browser control",
          path: ".agents/skills/browser-use/SKILL.md",
        },
      ],
    });
    vi.mocked(searchMentions).mockResolvedValue({
      ...FILE_INDEX_METADATA,
      items: [
        { path: ".agents/skills/browser-use/SKILL.md", kind: "file" },
        { path: ".agents/skills/browser-use/notes.md", kind: "file" },
      ],
      scan_status: "ready",
      is_stale: false,
      file_count: 2,
      error: null,
    });
    const { container } = renderComposer();

    const textbox = screen.getByRole("textbox", { name: "Message" });
    await user.type(textbox, "@browser");
    await screen.findByText("@.agents/skills/browser-use/SKILL.md");
    await user.keyboard("{Enter}");

    expect(textbox).toHaveValue("$browser-use ");
    expect(container.querySelector('[data-highlight="skill"]')).toHaveTextContent(
      "$browser-use",
    );

    await user.type(textbox, "@browser");
    await screen.findByText("@.agents/skills/browser-use/notes.md");
    await user.keyboard("{ArrowDown}{Enter}");
    expect(textbox).toHaveValue("$browser-use @.agents/skills/browser-use/notes.md ");
  });

  it("preserves globally ranked mixed mention results", async () => {
    const user = userEvent.setup();
    vi.mocked(searchMentions).mockResolvedValue({
      ...FILE_INDEX_METADATA,
      items: [
        { path: "target.py", kind: "file" },
        ...Array.from({ length: 7 }, (_, index) => ({
          kind: "agent" as const,
          name: `reviewer-${index}`,
          description: "Reviews target.py changes",
          path: `.agents/agents/reviewer-${index}.md`,
          enabled: true,
        })),
      ],
      scan_status: "ready",
      is_stale: false,
      file_count: 1,
      error: null,
    });
    renderComposer();

    await user.type(
      screen.getByRole("textbox", { name: "Message" }),
      "@target.py",
    );

    const options = await screen.findAllByRole("option");
    expect(options).toHaveLength(8);
    expect(options[0]).toHaveTextContent("@target.py");
  });

  it("does not override normal multiline ArrowUp navigation below the first line", () => {
    renderComposer({ inputHistory: ["latest request"] });
    const textbox = screen.getByRole("textbox", { name: "Message" });

    fireEvent.change(textbox, {
      target: {
        value: "first line\nsecond line",
        selectionStart: "first line\nsecond line".length,
      },
    });
    fireEvent.keyDown(textbox, { key: "ArrowUp" });

    expect(textbox).toHaveValue("first line\nsecond line");
  });

  it("opens the file picker when image inputs are unsupported", async () => {
    const user = userEvent.setup();
    const showPicker = vi.fn();
    const originalShowPicker = inputPrototype.showPicker;
    inputPrototype.showPicker = showPicker;

    try {
      renderComposer({ supportsImageInputs: false });

      await user.click(screen.getByRole("button", { name: "Attach files" }));

      expect(screen.getByRole("button", { name: "Attach files" })).toBeEnabled();
      expect(showPicker).toHaveBeenCalled();
    } finally {
      if (originalShowPicker) {
        inputPrototype.showPicker = originalShowPicker;
      } else {
        Reflect.deleteProperty(inputPrototype, "showPicker");
      }
    }
  });

  it("submits selected files separately from pasted images with the message", async () => {
    const user = userEvent.setup();
    const { onSubmit } = renderComposer();
    const image = new File(["binary"], "diagram.heif");

    const file = new File(["binary"], "report.pdf");
    await user.upload(document.querySelector('input[name="file-upload"]')!, [file, image]);
    expect(screen.getByText("report.pdf")).toBeInTheDocument();
    expect(screen.queryByLabelText("Preview report.pdf")).not.toBeInTheDocument();
    expect(await screen.findByText("diagram.heif")).toBeInTheDocument();

    await user.type(screen.getByRole("textbox", { name: "Message" }), "review this");
    await user.click(screen.getByRole("button", { name: "Send message" }));

    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    expect(onSubmit).toHaveBeenCalledWith({ text: "review this", images: [], files: [file, image] });
  });

  it("shows shell command affordances while typing a bang-prefixed input", async () => {
    const user = userEvent.setup();
    renderComposer();

    await user.type(screen.getByRole("textbox", { name: "Message" }), "!ls -la");

    function hasAppTooltip(text: string) {
      return Array.from(document.querySelectorAll("[data-app-tooltip]")).some(
        (node) => node.textContent?.includes(text),
      );
    }

    expect(screen.queryByLabelText("Shell command mode")).not.toBeInTheDocument();
    expect(
      screen.getByText("Enter will run this command in the workspace shell."),
    ).toBeInTheDocument();
    expect(screen.getByPlaceholderText("Run a shell command...")).toBeInTheDocument();
    const runButton = screen.getByRole("button", { name: "Run command" });
    expect(runButton).not.toHaveAttribute("title");

    const actionsButton = screen.getByRole("button", { name: "Attach files" });
    expect(actionsButton).toBeDisabled();
    expect(actionsButton).not.toHaveAttribute("title");
    const actionsTooltipTrigger = actionsButton.closest("[data-action-tooltip-trigger]");
    expect(actionsTooltipTrigger).not.toBeNull();
    await user.hover(actionsTooltipTrigger!);
    await waitFor(() => {
      expect(hasAppTooltip("Files cannot be attached to shell commands")).toBe(true);
    });
  });

  it("shows an empty shell command hint immediately after typing bang", async () => {
    const user = userEvent.setup();
    renderComposer();

    await user.type(screen.getByRole("textbox", { name: "Message" }), "!");

    expect(
      screen.getByText("Shell command mode: type a command after !"),
    ).toBeInTheDocument();
  });

  it("submits bang-prefixed input as trimmed text", async () => {
    const user = userEvent.setup();
    const { onSubmit } = renderComposer();

    await user.type(screen.getByRole("textbox", { name: "Message" }), "!pwd{enter}");

    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    expect(onSubmit).toHaveBeenCalledWith({ text: "!pwd", images: [] });
  });

  it("refocuses the message input after a submitted command completes", async () => {
    const user = userEvent.setup();
    const { onSubmit, resolveSubmit } = renderSubmittingComposer();

    await user.type(screen.getByRole("textbox", { name: "Message" }), "!pwd{enter}");

    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    expect(screen.getByRole("textbox", { name: "Message" })).toBeDisabled();

    resolveSubmit();

    await waitFor(() => {
      expect(screen.getByRole("textbox", { name: "Message" })).toHaveFocus();
    });
  });

  it("lets the user type a follow-up immediately after sending with Enter", async () => {
    const user = userEvent.setup();
    const { resolveSubmit } = renderSubmittingComposer(true);
    const textbox = screen.getByRole("textbox", { name: "Message" });
    await user.type(textbox, "first{enter}");
    expect(textbox).toBeDisabled();
    textbox.blur();
    resolveSubmit();

    await waitFor(() => expect(textbox).toHaveFocus());
    expect(textbox).toHaveAttribute("placeholder", "Send a follow-up...");
    const actions = screen.getByRole("group", { name: "Message actions" });
    const thinking = document.querySelector('[data-prompt-glyph="working"]')!;
    expect(textbox.compareDocumentPosition(thinking) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(actions.firstElementChild).toBe(thinking);
    await user.keyboard("second");
    expect(textbox).toHaveValue("second");
  });

  it("shows a processing rail when the composer is locked by an active turn", () => {
    const { container } = renderComposer({
      inputEnabled: false,
      isProcessing: true,
    });

    expect(screen.getByRole("textbox", { name: "Message" })).toBeDisabled();
    expect(container.querySelector("[data-composer-input-row][data-processing]")).toBeInTheDocument();
    expect(container.querySelector("[data-composer-input-row][data-follow-up-ready]")).not.toBeInTheDocument();
    expect(container.querySelector(".composer__processing-indicator")).not.toBeInTheDocument();
    expect(container.querySelector(".composer__processing-bar")).not.toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Assistant is processing");
  });

  it("uses the follow-up-ready ambient state while processing accepts drafted follow-ups", () => {
    const { container } = renderComposer({
      inputEnabled: false,
      isProcessing: true,
      canQueueFollowUp: true,
    });

    expect(screen.getByRole("textbox", { name: "Message" })).toBeEnabled();
    expect(screen.getByPlaceholderText("Send a follow-up...")).toBeInTheDocument();
    expect(container.querySelector("[data-composer-input-row][data-follow-up-ready]")).toBeInTheDocument();
    expect(container.querySelector("[data-composer-input-row][data-processing]")).not.toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent(
      "Assistant is working. You can draft a follow-up.",
    );
  });

  it("keeps shell mode visual precedence over the follow-up-ready ambient state", async () => {
    const user = userEvent.setup();
    const { container } = renderComposer({
      inputEnabled: false,
      isProcessing: true,
      canQueueFollowUp: true,
    });

    await user.type(screen.getByRole("textbox", { name: "Message" }), "!pwd");

    expect(container.querySelector("[data-composer-input-row][data-shell]")).toBeInTheDocument();
    expect(container.querySelector("[data-composer-input-row][data-follow-up-ready]")).not.toBeInTheDocument();
  });

  it("keeps recording visual precedence over the follow-up-ready ambient state", async () => {
    const user = userEvent.setup();
    const { container } = renderComposer({
      inputEnabled: false,
      isProcessing: true,
      canQueueFollowUp: true,
    });

    await user.click(screen.getByRole("button", { name: "Start dictation" }));

    expect(await screen.findByRole("button", { name: "Stop dictation recording" })).toBeInTheDocument();
    expect(container.querySelector("[data-composer-input-row][data-recording]")).toBeInTheDocument();
    expect(container.querySelector("[data-composer-input-row][data-follow-up-ready]")).not.toBeInTheDocument();
  });

  it("keeps idle submit behavior unchanged", async () => {
    const user = userEvent.setup();
    const { onSubmit } = renderComposer();

    await user.type(screen.getByRole("textbox", { name: "Message" }), "normal follow up{enter}");

    await waitFor(() => expect(onSubmit).toHaveBeenCalledWith({
      text: "normal follow up",
      images: [],
    }));
    expect(screen.queryByRole("menu", { name: "Choose follow-up delivery" })).not.toBeInTheDocument();
  });

  it("opens follow-up timing choices when submitting during processing", async () => {
    const user = userEvent.setup();
    const { onSubmit } = renderComposer({
      inputEnabled: false,
      isProcessing: true,
      canQueueFollowUp: true,
    });

    await user.type(screen.getByRole("textbox", { name: "Message" }), "while busy{enter}");

    expect(onSubmit).not.toHaveBeenCalled();
    expect(screen.getByRole("menu", { name: "Choose follow-up delivery" })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: /After next safe checkpoint/ })).toHaveAttribute(
      "data-active",
    );
    expect(screen.getByRole("menuitem", { name: /After assistant finishes/ })).not.toHaveAttribute(
      "data-active",
    );
  });

  it("submits the default follow-up choice with Enter while the textbox keeps focus", async () => {
    const user = userEvent.setup();
    const { onSubmit } = renderComposer({
      inputEnabled: false,
      isProcessing: true,
      canQueueFollowUp: true,
    });
    const textbox = screen.getByRole("textbox", { name: "Message" });

    await user.type(textbox, "default checkpoint{enter}");
    fireEvent.keyDown(textbox, { key: "Enter" });

    await waitFor(() => expect(onSubmit).toHaveBeenCalledWith({
      text: "default checkpoint",
      images: [],
      followUpDelivery: "checkpoint",
    }));
  });

  it("keeps focus in search when a queued follow-up finishes submitting", async () => {
    const user = userEvent.setup();
    let finish!: () => void;
    const pending = new Promise<void>((resolve) => { finish = resolve; });
    const { onSubmit } = renderComposer({
      inputEnabled: false,
      isProcessing: true,
      canQueueFollowUp: true,
    });
    onSubmit.mockReturnValueOnce(pending);
    renderWithProviders(<input type="search" aria-label="File search" />);
    const textbox = screen.getByRole("textbox", { name: "Message" });
    const search = screen.getByRole("searchbox", { name: "File search" });

    await user.type(textbox, "follow-up{enter}{enter}");
    expect(onSubmit).toHaveBeenCalledOnce();
    await user.click(search);
    await act(async () => {
      finish();
      await pending;
    });

    expect(textbox).toHaveValue("");
    expect(search).toHaveFocus();
  });

  it("navigates follow-up timing choices with arrow keys", async () => {
    const user = userEvent.setup();
    const { onSubmit } = renderComposer({
      inputEnabled: false,
      isProcessing: true,
      canQueueFollowUp: true,
    });
    const textbox = screen.getByRole("textbox", { name: "Message" });

    await user.type(textbox, "send later{enter}");
    fireEvent.keyDown(textbox, { key: "ArrowDown" });
    expect(screen.getByRole("menuitem", { name: /After assistant finishes/ })).toHaveAttribute(
      "data-active",
    );
    fireEvent.keyDown(textbox, { key: "Enter" });

    await waitFor(() => expect(onSubmit).toHaveBeenCalledWith({
      text: "send later",
      images: [],
      followUpDelivery: "after_finish",
    }));
  });

  it("wraps follow-up timing navigation upward and closes with Escape", async () => {
    const user = userEvent.setup();
    const { onSubmit } = renderComposer({
      inputEnabled: false,
      isProcessing: true,
      canQueueFollowUp: true,
    });
    const textbox = screen.getByRole("textbox", { name: "Message" });

    await user.type(textbox, "wrapped later{enter}");
    fireEvent.keyDown(textbox, { key: "ArrowUp" });
    expect(screen.getByRole("menuitem", { name: /After assistant finishes/ })).toHaveAttribute(
      "data-active",
    );
    fireEvent.keyDown(textbox, { key: "Escape" });

    expect(screen.queryByRole("menu", { name: "Choose follow-up delivery" })).not.toBeInTheDocument();
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("offers a clickable follow-up submit while interrupt is available", async () => {
    const user = userEvent.setup();
    const { onSubmit } = renderComposer({
      inputEnabled: false,
      isProcessing: true,
      canQueueFollowUp: true,
      canInterrupt: true,
      onInterrupt: vi.fn(),
    });

    expect(screen.getByRole("button", { name: "Interrupt current run" })).toBeInTheDocument();

    await user.type(screen.getByRole("textbox", { name: "Message" }), "while busy");
    await user.click(screen.getByRole("button", { name: "Send message" }));

    expect(onSubmit).not.toHaveBeenCalled();
    expect(screen.getByRole("menu", { name: "Choose follow-up delivery" })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: /After next safe checkpoint/ })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: /After assistant finishes/ })).toBeInTheDocument();
  });

  it("sends checkpoint follow-ups to the backend queue immediately", async () => {
    const user = userEvent.setup();
    const { onSubmit } = renderComposer({
      inputEnabled: false,
      isProcessing: true,
      canQueueFollowUp: true,
    });

    await user.type(screen.getByRole("textbox", { name: "Message" }), "send at checkpoint{enter}");
    await user.click(screen.getByRole("menuitem", { name: /After next safe checkpoint/ }));

    await waitFor(() => expect(onSubmit).toHaveBeenCalledWith({
      text: "send at checkpoint",
      images: [],
      followUpDelivery: "checkpoint",
    }));
    expect(screen.getByRole("textbox", { name: "Message" })).toHaveValue("");
  });

  it("closes stale follow-up timing choices when the session becomes unsafe", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    const { rerender } = renderWithProviders(
      <Composer
        inputEnabled={false}
        sessionEnded={false}
        liveSessionId="live-1"
        supportsImageInputs
        interactiveMode={false}
        isSubmitting={false}
        isProcessing
        canQueueFollowUp
        onSubmit={onSubmit}
      />,
    );

    await user.type(screen.getByRole("textbox", { name: "Message" }), "while busy{enter}");
    expect(screen.getByRole("menu", { name: "Choose follow-up delivery" })).toBeInTheDocument();

    rerender(
      <Composer
        inputEnabled={false}
        sessionEnded
        liveSessionId={null}
        supportsImageInputs
        interactiveMode={false}
        isSubmitting={false}
        isProcessing={false}
        canQueueFollowUp={false}
        onSubmit={onSubmit}
      />,
    );

    await waitFor(() => {
      expect(screen.queryByRole("menu", { name: "Choose follow-up delivery" })).not.toBeInTheDocument();
    });
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("blocks bang-prefixed checkpoint follow-ups while processing", async () => {
    const user = userEvent.setup();
    const { onSubmit } = renderComposer({
      inputEnabled: false,
      isProcessing: true,
      canQueueFollowUp: true,
    });

    await user.type(screen.getByRole("textbox", { name: "Message" }), "!pwd{enter}");
    await user.click(screen.getByRole("menuitem", { name: /After next safe checkpoint/ }));

    expect(onSubmit).not.toHaveBeenCalled();
    expect(
      screen.getByText("Shell commands cannot be sent as follow-ups while the assistant is processing."),
    ).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Message" })).toHaveValue("!pwd");
  });

  it("activates follow-up timing choices from the keyboard", async () => {
    const user = userEvent.setup();
    const { onSubmit } = renderComposer({
      inputEnabled: false,
      isProcessing: true,
      canQueueFollowUp: true,
    });

    await user.type(screen.getByRole("textbox", { name: "Message" }), "keyboard checkpoint{enter}");
    screen.getByRole("menuitem", { name: /After next safe checkpoint/ }).focus();
    await user.keyboard("{Enter}");

    await waitFor(() => expect(onSubmit).toHaveBeenCalledWith({
      text: "keyboard checkpoint",
      images: [],
      followUpDelivery: "checkpoint",
    }));

    await user.type(screen.getByRole("textbox", { name: "Message" }), "keyboard later{enter}");
    screen.getByRole("menuitem", { name: /After assistant finishes/ }).focus();
    await user.keyboard(" ");

    await waitFor(() => expect(onSubmit).toHaveBeenLastCalledWith({
      text: "keyboard later",
      images: [],
      followUpDelivery: "after_finish",
    }));
  });

  it("queues after-finish follow-ups through submit", async () => {
    const user = userEvent.setup();
    const { onSubmit } = renderComposer({
      inputEnabled: false,
      isProcessing: true,
      canQueueFollowUp: true,
    });

    await user.type(screen.getByRole("textbox", { name: "Message" }), "queued for later{enter}");
    await user.click(screen.getByRole("menuitem", { name: /After assistant finishes/ }));

    await waitFor(() => expect(onSubmit).toHaveBeenCalledWith({
      text: "queued for later",
      images: [],
      followUpDelivery: "after_finish",
    }));
    expect(screen.getByRole("textbox", { name: "Message" })).toHaveValue("");
    expect(screen.getByRole("textbox", { name: "Message" })).toHaveFocus();
  });

  it("blocks bang-prefixed queued manual follow-ups while processing", async () => {
    const user = userEvent.setup();
    const { onSubmit } = renderComposer({
      inputEnabled: false,
      isProcessing: true,
      canQueueFollowUp: true,
    });

    await user.type(screen.getByRole("textbox", { name: "Message" }), "!pwd{enter}");
    await user.click(screen.getByRole("menuitem", { name: /After assistant finishes/ }));

    expect(onSubmit).not.toHaveBeenCalled();
    expect(screen.queryByLabelText("Queued follow-up")).not.toBeInTheDocument();
    expect(
      screen.getByText("Shell commands cannot be sent as follow-ups while the assistant is processing."),
    ).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Message" })).toHaveValue("!pwd");
  });

  it("shows, edits, cancels, and manually sends a backend queued follow-up", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    const onCancelQueuedFollowUp = vi.fn().mockResolvedValue(undefined);
    const onSendQueuedFollowUp = vi.fn().mockResolvedValue(undefined);
    renderWithProviders(
      <Composer
        inputEnabled
        sessionEnded={false}
        liveSessionId="live-1"
        supportsImageInputs
        interactiveMode={false}
        isSubmitting={false}
        isProcessing={false}
        canQueueFollowUp
        queuedFollowUp={{
          id: "follow-1",
          delivery: "after_finish",
          text: "queued for later",
          file_paths: [],
          image_attachments: [],
          image_count: 0,
          created_at: "2026-06-29T00:00:00Z",
          failed: false,
          error: null,
        }}
        onSubmit={onSubmit}
        onCancelQueuedFollowUp={onCancelQueuedFollowUp}
        onSendQueuedFollowUp={onSendQueuedFollowUp}
      />,
    );

    expect(screen.getByLabelText("Queued follow-up")).toHaveTextContent("queued for later");
    await user.click(screen.getByRole("button", { name: "Edit" }));
    await waitFor(() => expect(onCancelQueuedFollowUp).toHaveBeenCalledWith("follow-1"));
    expect(screen.getByRole("textbox", { name: "Message" })).toHaveValue("queued for later");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onCancelQueuedFollowUp).toHaveBeenCalledTimes(2);
    await user.click(screen.getByRole("button", { name: "Send now" }));
    expect(onSendQueuedFollowUp).toHaveBeenCalledWith("follow-1");
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("renders follow-up dock action buttons with hover-capable variant attributes", () => {
    renderWithProviders(
      <Composer
        inputEnabled
        sessionEnded={false}
        liveSessionId="live-1"
        interactiveMode={false}
        isSubmitting={false}
        isProcessing={false}
        canQueueFollowUp
        supportsImageInputs
        queuedFollowUp={{
          id: "follow-1",
          delivery: "after_finish",
          text: "queued for later",
          file_paths: [],
          image_attachments: [],
          image_count: 0,
          created_at: "2026-06-29T00:00:00Z",
          failed: false,
          error: null,
        }}
        onSubmit={vi.fn().mockResolvedValue(undefined)}
        onCancelQueuedFollowUp={vi.fn().mockResolvedValue(undefined)}
        onSendQueuedFollowUp={vi.fn().mockResolvedValue(undefined)}
      />,
    );

    const dock = screen.getByLabelText("Queued follow-up");
    expect(dock).toHaveAttribute("data-follow-up-dock");
    const actions = dock.querySelector("[data-follow-up-actions]");
    expect(actions).not.toBeNull();

    const edit = screen.getByRole("button", { name: "Edit" });
    const cancel = screen.getByRole("button", { name: "Cancel" });
    const sendNow = screen.getByRole("button", { name: "Send now" });

    expect(edit).toHaveAttribute("data-variant", "ghost");
    expect(cancel).toHaveAttribute("data-variant", "ghost");
    expect(sendNow).toHaveAttribute("data-variant", "outline");
    expect(actions).toContainElement(edit);
    expect(actions).toContainElement(cancel);
    expect(actions).toContainElement(sendNow);
  });

  it("disables manual send-now for after-finish queued follow-ups while processing", async () => {
    const user = userEvent.setup();
    const onSendQueuedFollowUp = vi.fn().mockResolvedValue(undefined);
    renderWithProviders(
      <Composer
        inputEnabled={false}
        sessionEnded={false}
        liveSessionId="live-1"
        supportsImageInputs
        interactiveMode={false}
        isSubmitting={false}
        isProcessing
        canQueueFollowUp
        queuedFollowUp={{
          id: "follow-1",
          delivery: "after_finish",
          text: "queued for later",
          file_paths: [],
          image_attachments: [],
          image_count: 0,
          created_at: "2026-06-29T00:00:00Z",
          failed: false,
          error: null,
        }}
        onSubmit={vi.fn()}
        onSendQueuedFollowUp={onSendQueuedFollowUp}
      />,
    );

    const sendNow = screen.getByRole("button", { name: "Send now" });
    expect(sendNow).toBeDisabled();
    await user.click(sendNow);
    expect(onSendQueuedFollowUp).not.toHaveBeenCalled();
  });

  it("renders backend queued follow-up failures", () => {
    renderWithProviders(
      <Composer
        inputEnabled={false}
        sessionEnded={false}
        liveSessionId="live-1"
        supportsImageInputs
        interactiveMode={false}
        isSubmitting={false}
        isProcessing
        canQueueFollowUp
        queuedFollowUp={{
          id: "follow-1",
          delivery: "after_finish",
          text: "retry later",
          file_paths: [],
          image_attachments: [],
          image_count: 1,
          created_at: "2026-06-29T00:00:00Z",
          failed: true,
          error: "Auto-send failed",
        }}
        onSubmit={vi.fn()}
      />,
    );

    expect(screen.getByLabelText("Queued follow-up")).toHaveTextContent("retry later");
    expect(screen.getByText("Auto-send failed")).toBeInTheDocument();
    expect(screen.getByLabelText("Queued follow-up")).toHaveTextContent("1 image");
  });

  it("renders checkpoint queued follow-ups without manual send-now", () => {
    renderWithProviders(
      <Composer
        inputEnabled={false}
        sessionEnded={false}
        liveSessionId="live-1"
        supportsImageInputs
        interactiveMode={false}
        isSubmitting={false}
        isProcessing
        canQueueFollowUp
        queuedFollowUp={{
          id: "follow-1",
          delivery: "checkpoint",
          text: "steer current turn",
          file_paths: [],
          image_attachments: [],
          image_count: 0,
          created_at: "2026-06-29T00:00:00Z",
          failed: false,
          error: null,
        }}
        onSubmit={vi.fn()}
        onSendQueuedFollowUp={vi.fn()}
      />,
    );

    expect(screen.getByLabelText("Queued follow-up")).toHaveTextContent(
      "after next checkpoint",
    );
    expect(screen.getByRole("button", { name: "Send now" })).toBeDisabled();
  });

  const backgroundResult = {
    id: "result-1",
    kind: "background_result" as const,
    delivery: "checkpoint" as const,
    text: "command: build",
    file_paths: [],
    image_attachments: [],
    image_count: 0,
    created_at: "2026-06-29T00:00:00Z",
    failed: false,
  };

  it("hides the queue when only background results are pending", () => {
    renderComposer({ queuedFollowUps: [backgroundResult] });
    expect(screen.queryByLabelText(/Queued follow-up/)).not.toBeInTheDocument();
  });

  it("counts and displays only user follow-ups in a mixed queue", () => {
    renderComposer({ queuedFollowUps: [
      backgroundResult,
      { ...backgroundResult, id: "user-1", kind: "user", text: "my message" },
    ] });
    const queue = screen.getByLabelText("Queued follow-up");
    expect(queue).toHaveTextContent("my message");
    expect(queue).not.toHaveTextContent("command: build");
  });

  it("renders multiple queued follow-ups and still accepts another draft", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    renderWithProviders(
      <Composer
        inputEnabled={false}
        sessionEnded={false}
        liveSessionId="live-1"
        supportsImageInputs
        interactiveMode={false}
        isSubmitting={false}
        isProcessing
        canQueueFollowUp
        queuedFollowUps={[
          {
            id: "follow-1",
            delivery: "checkpoint",
            text: "first queued",
            file_paths: [],
            image_attachments: [],
            image_count: 0,
            created_at: "2026-06-29T00:00:00Z",
            failed: false,
            error: null,
          },
          {
            id: "follow-2",
            delivery: "after_finish",
            text: "second queued",
            file_paths: [],
            image_attachments: [],
            image_count: 0,
            created_at: "2026-06-29T00:00:01Z",
            failed: false,
            error: null,
          },
        ]}
        onSubmit={onSubmit}
        onSendQueuedFollowUp={vi.fn()}
      />,
    );

    const queue = screen.getByLabelText("Queued follow-ups");
    const input = screen.getByRole("textbox", { name: "Message" });
    expect(queue).toAppearBefore(input);
    expect(queue).toHaveTextContent("first queued");
    expect(queue).toHaveTextContent("second queued");

    await user.type(input, "third queued{enter}");
    await user.click(screen.getByRole("menuitem", { name: /After assistant finishes/ }));

    await waitFor(() => expect(onSubmit).toHaveBeenCalledWith({
      text: "third queued",
      images: [],
      followUpDelivery: "after_finish",
    }));
  });

  it("restores interrupted input into the textbox", async () => {
    const onConsumed = vi.fn();
    renderComposer({
      inputEnabled: true,
      restoredInput: "restore this",
      onRestoredInputConsumed: onConsumed,
    });

    await waitFor(() => {
      expect(screen.getByRole("textbox", { name: "Message" })).toHaveValue("restore this");
    });
    expect(onConsumed).toHaveBeenCalledTimes(1);
  });

  it("polls cold file-index scans until file mention results are ready", async () => {
    const user = userEvent.setup();
    vi.mocked(searchMentions)
      .mockResolvedValueOnce({
        ...FILE_INDEX_METADATA,
        items: [],
        scan_status: "scanning",
        is_stale: false,
        file_count: 0,
        error: null,
      })
      .mockResolvedValueOnce({
        ...FILE_INDEX_METADATA,
        items: [{ path: "src/main.py", kind: "file" }],
        scan_status: "ready",
        is_stale: false,
        file_count: 1,
        error: null,
      });
    renderComposer();

    await user.type(screen.getByRole("textbox", { name: "Message" }), "@");

    expect(await screen.findByText("Indexing files...")).toBeInTheDocument();
    expect(await screen.findByText("@src/main.py", {}, { timeout: 2_000 })).toBeInTheDocument();
    expect(searchMentions).toHaveBeenCalledTimes(2);
    expect(vi.mocked(searchMentions).mock.calls[0]).toEqual([
      null,
      "",
      8,
      { refresh: true },
    ]);
    expect(vi.mocked(searchMentions).mock.calls[1]).toEqual([null, "", 8, undefined]);
    expect(screen.queryByText("Indexing files...")).not.toBeInTheDocument();
  });

  it("polls stale file-index refreshes while preserving items", async () => {
    const user = userEvent.setup();
    vi.mocked(searchMentions)
      .mockResolvedValueOnce({
        ...FILE_INDEX_METADATA,
        items: [{ path: "src/old.py", kind: "file" }],
        scan_status: "scanning",
        is_stale: true,
        file_count: 1,
        error: null,
      })
      .mockResolvedValueOnce({
        ...FILE_INDEX_METADATA,
        items: [{ path: "src/main.py", kind: "file" }],
        scan_status: "ready",
        is_stale: false,
        file_count: 1,
        error: null,
      });
    renderComposer();

    await user.type(screen.getByRole("textbox", { name: "Message" }), "@ma");

    expect(await screen.findByText("@src/old.py")).toBeInTheDocument();
    expect(screen.getByText("Refreshing file index...")).toBeInTheDocument();
    expect(await screen.findByText("@src/main.py", {}, { timeout: 2_000 })).toBeInTheDocument();
    expect(searchMentions).toHaveBeenCalledTimes(2);
    expect(vi.mocked(searchMentions).mock.calls[0]?.[3]).toEqual({
      refresh: true,
    });
    expect(vi.mocked(searchMentions).mock.calls[1]?.[3]).toBeUndefined();
    expect(screen.queryByText("Refreshing file index...")).not.toBeInTheDocument();
  });

  it("refreshes only the first dispatched search for each active at token", async () => {
    const user = userEvent.setup();
    renderComposer();
    const textbox = screen.getByRole("textbox", { name: "Message" });

    await user.type(textbox, "@first");
    await waitFor(() => expect(searchMentions).toHaveBeenCalledTimes(1));
    await user.type(textbox, " @second");
    await waitFor(() => expect(searchMentions).toHaveBeenCalledTimes(2));

    expect(
      vi
        .mocked(searchMentions)
        .mock.calls.filter((call) => call[3]?.refresh === true),
    ).toHaveLength(2);
  });

  it("refreshes a directly replaced mention at the same input offset", async () => {
    renderComposer();
    const textbox = screen.getByRole("textbox", { name: "Message" });

    fireEvent.change(textbox, {
      target: { value: "@old", selectionStart: 4 },
    });
    await waitFor(() => expect(searchMentions).toHaveBeenCalledTimes(1));

    fireEvent.change(textbox, {
      target: { value: "@new", selectionStart: 4 },
    });
    await waitFor(() => expect(searchMentions).toHaveBeenCalledTimes(2));

    expect(searchMentions).toHaveBeenNthCalledWith(
      2,
      null,
      "new",
      8,
      { refresh: true },
    );
  });

  it("keeps the refresh pending through rapid typing before debounce", async () => {
    vi.useFakeTimers();
    renderComposer();
    const textbox = screen.getByRole("textbox", { name: "Message" });

    fireEvent.change(textbox, {
      target: { value: "@", selectionStart: 1 },
    });
    fireEvent.change(textbox, {
      target: { value: "@new", selectionStart: 4 },
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(119);
    });
    expect(searchMentions).not.toHaveBeenCalled();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });

    expect(searchMentions).toHaveBeenCalledTimes(1);
    expect(searchMentions).toHaveBeenCalledWith(
      null,
      "new",
      8,
      { refresh: true },
    );
    vi.useRealTimers();
  });

  it("does not poll dismissed file mention completions", async () => {
    const user = userEvent.setup();
    vi.mocked(searchMentions).mockResolvedValue({
      ...FILE_INDEX_METADATA,
      items: [],
      scan_status: "scanning",
      is_stale: false,
      file_count: 0,
      error: null,
    });
    renderComposer();

    const textbox = screen.getByRole("textbox", { name: "Message" });
    await user.type(textbox, "@");
    expect(await screen.findByText("Indexing files...")).toBeInTheDocument();
    fireEvent.keyDown(textbox, { key: "Escape" });
    await new Promise((resolve) => window.setTimeout(resolve, 650));

    expect(searchMentions).toHaveBeenCalledTimes(1);
    expect(screen.queryByText("Indexing files...")).not.toBeInTheDocument();
  });

  it("shows scan failure messages", async () => {
    const user = userEvent.setup();
    vi.mocked(searchMentions).mockResolvedValueOnce({
      ...FILE_INDEX_METADATA,
      items: [],
      scan_status: "failed",
      is_stale: false,
      file_count: 0,
      error: "git failed",
    });
    renderComposer();

    await user.type(screen.getByRole("textbox", { name: "Message" }), "@");

    expect(await screen.findByText("git failed")).toBeInTheDocument();
  });

  it("shows refresh failures while preserving stale suggestions", async () => {
    const user = userEvent.setup();
    vi.mocked(searchMentions).mockResolvedValueOnce({
      ...FILE_INDEX_METADATA,
      items: [{ path: "src/old.py", kind: "file" }],
      scan_status: "failed",
      is_stale: false,
      file_count: 1,
      error: "refresh failed",
    });
    renderComposer();

    await user.type(screen.getByRole("textbox", { name: "Message" }), "@old");

    expect(await screen.findByText("@src/old.py")).toBeInTheDocument();
    expect(screen.getByText("refresh failed")).toBeInTheDocument();
  });

  it("shows when the mention index reached its safety limit", async () => {
    const user = userEvent.setup();
    vi.mocked(searchMentions).mockResolvedValueOnce({
      ...FILE_INDEX_METADATA,
      truncated: true,
      items: [{ path: "src/main.py", kind: "file" }],
      scan_status: "ready",
      is_stale: false,
      file_count: 100_000,
      error: null,
    });
    renderComposer();

    await user.type(screen.getByRole("textbox", { name: "Message" }), "@main");

    expect(await screen.findByText("@src/main.py")).toBeInTheDocument();
    expect(
      screen.getByText("File index limit reached; some files may be omitted."),
    ).toBeInTheDocument();
  });

  it("discards older file completion responses", async () => {
    const user = userEvent.setup();
    let resolveFirst: ((value: Awaited<ReturnType<typeof searchMentions>>) => void) | undefined;
    vi.mocked(searchMentions)
      .mockReturnValueOnce(new Promise((resolve) => { resolveFirst = resolve; }))
      .mockResolvedValueOnce({
        ...FILE_INDEX_METADATA,
        items: [{ path: "beta.txt", kind: "file" }],
        scan_status: "ready",
        is_stale: false,
        file_count: 1,
        error: null,
      });
    renderComposer();

    await user.type(screen.getByRole("textbox", { name: "Message" }), "@a");
    await waitFor(() => expect(searchMentions).toHaveBeenCalledTimes(1));
    await user.type(screen.getByRole("textbox", { name: "Message" }), "b");
    if (!resolveFirst) {
      throw new Error("first search did not start");
    }
    resolveFirst({
      ...FILE_INDEX_METADATA,
      items: [{ path: "alpha.txt", kind: "file" }],
      scan_status: "ready",
      is_stale: false,
      file_count: 1,
      error: null,
    });

    expect(await screen.findByText("@beta.txt")).toBeInTheDocument();
    expect(screen.queryByText("@alpha.txt")).not.toBeInTheDocument();
  });

  it("parses token mentions without treating later at signs as new triggers", async () => {
    const user = userEvent.setup();
    vi.mocked(searchMentions).mockResolvedValueOnce({
      ...FILE_INDEX_METADATA,
      items: [{ path: "icons/icon@2x.png", kind: "image" }],
      scan_status: "ready",
      is_stale: false,
      file_count: 1,
      error: null,
    });
    renderComposer();

    await user.type(screen.getByRole("textbox", { name: "Message" }), "@icons/icon@2");

    expect(await screen.findByText("@icons/icon@2x.png")).toBeInTheDocument();
    expect(searchMentions).toHaveBeenLastCalledWith(
      null,
      "icons/icon@2",
      8,
      { refresh: true },
    );
  });

  it("does not open file completions for email or import-alias tokens", async () => {
    const user = userEvent.setup();
    renderComposer();
    const textbox = screen.getByRole("textbox", { name: "Message" });

    await user.type(textbox, "user@example.com");
    expect(screen.queryByRole("listbox", { name: "Workspace file suggestions" })).not.toBeInTheDocument();

    await user.clear(textbox);
    await user.type(textbox, "@/components");
    expect(screen.queryByRole("listbox", { name: "Workspace file suggestions" })).not.toBeInTheDocument();
  });

  it("opens and inserts skill tag completions", async () => {
    const user = userEvent.setup();
    vi.mocked(searchSkillMentions).mockResolvedValue({
      items: [
        {
          name: "release-writing",
          description: "Write release notes",
          path: ".agents/skills/release-writing/SKILL.md",
        },
      ],
    });
    renderComposer();

    const textbox = screen.getByRole("textbox", { name: "Message" });
    await user.type(textbox, "$rel");

    expect(await screen.findByRole("listbox", { name: "Skill suggestions" })).toBeInTheDocument();
    expect(await screen.findByText("$release-writing", { exact: false })).toHaveTextContent(
      "$release-writing (Write release notes)",
    );
    await user.keyboard("{Enter}");
    expect(textbox).toHaveValue("$release-writing ");
  });

  it("clicks skill tag completions", async () => {
    const user = userEvent.setup();
    vi.mocked(searchSkillMentions).mockResolvedValue({
      items: [
        {
          name: "shadcn",
          description: "Compose UI",
          path: ".agents/skills/shadcn/SKILL.md",
        },
      ],
    });
    renderComposer();

    const textbox = screen.getByRole("textbox", { name: "Message" });
    await user.type(textbox, "Use $sha");
    await user.click(await screen.findByText("$shadcn", { exact: false }));

    expect(textbox).toHaveValue("Use $shadcn ");
  });

  it("discards older skill completion responses", async () => {
    const user = userEvent.setup();
    let resolveFirst: ((value: Awaited<ReturnType<typeof searchSkillMentions>>) => void) | undefined;
    vi.mocked(searchSkillMentions)
      .mockReturnValueOnce(new Promise((resolve) => { resolveFirst = resolve; }))
      .mockResolvedValueOnce({
        items: [
          {
            name: "beta",
            description: "Second skill",
            path: ".agents/skills/beta/SKILL.md",
          },
        ],
      });
    renderComposer();

    await user.type(screen.getByRole("textbox", { name: "Message" }), "$a");
    await waitFor(() => expect(searchSkillMentions).toHaveBeenCalledTimes(1));
    await user.type(screen.getByRole("textbox", { name: "Message" }), "b");
    if (!resolveFirst) {
      throw new Error("first skill search did not start");
    }
    resolveFirst({
      items: [
        {
          name: "alpha",
          description: "First skill",
          path: ".agents/skills/alpha/SKILL.md",
        },
      ],
    });

    expect(await screen.findByText("$beta", { exact: false })).toBeInTheDocument();
    expect(screen.queryByText("$alpha", { exact: false })).not.toBeInTheDocument();
  });

  it("dismisses skill completions until the token changes", async () => {
    const user = userEvent.setup();
    vi.mocked(searchSkillMentions).mockResolvedValue({
      items: [
        {
          name: "writer",
          description: "Write prose",
          path: ".agents/skills/writer/SKILL.md",
        },
      ],
    });
    renderComposer();

    const textbox = screen.getByRole("textbox", { name: "Message" });
    await user.type(textbox, "$w");
    expect(await screen.findByRole("listbox", { name: "Skill suggestions" })).toBeInTheDocument();
    fireEvent.keyDown(textbox, { key: "Escape" });
    expect(screen.queryByRole("listbox", { name: "Skill suggestions" })).not.toBeInTheDocument();

    await user.type(textbox, "r");

    expect(await screen.findByRole("listbox", { name: "Skill suggestions" })).toBeInTheDocument();
  });

  it("does not open skill completions for shell variables or shell mode", async () => {
    const user = userEvent.setup();
    renderComposer();
    const textbox = screen.getByRole("textbox", { name: "Message" });

    await user.type(textbox, "echo $1 ${{foo}} $(pwd)");
    expect(screen.queryByRole("listbox", { name: "Skill suggestions" })).not.toBeInTheDocument();

    await user.clear(textbox);
    await user.type(textbox, "!echo $skill");
    expect(screen.queryByRole("listbox", { name: "Skill suggestions" })).not.toBeInTheDocument();
    expect(searchSkillMentions).toHaveBeenCalledWith("", 200);
    expect(searchSkillMentions).toHaveBeenCalledTimes(1);
  });

  it("submits the only highlighted slash command after pointer and keyboard navigation", async () => {
    const user = userEvent.setup();
    vi.mocked(searchSlashCommands).mockResolvedValue([
      { name: "/plan", description: "Plan", kind: "local_command" },
      { name: "/review", description: "Review", kind: "command" },
    ]);
    const { onSubmit } = renderComposer();
    await user.type(screen.getByRole("textbox", { name: "Message" }), "/");
    const [first, second] = await screen.findAllByRole("option");
    await user.hover(second);
    expect(screen.getByRole("option", { selected: true })).toBe(second);
    await user.keyboard("{ArrowUp}");
    expect(screen.getByRole("option", { selected: true })).toBe(first);
    fireEvent.mouseMove(second);
    await user.keyboard("{Enter}");
    expect(onSubmit).toHaveBeenCalledWith(expect.objectContaining({ text: "/review" }));
  });

  it("renders slash command descriptions inline in parentheses", async () => {
    const user = userEvent.setup();
    vi.mocked(searchSlashCommands).mockResolvedValue([
      {
        name: "/plan",
        description: "Plan Mode Non-Interactive",
        kind: "local_command",
      },
    ]);
    renderComposer();

    await user.type(screen.getByRole("textbox", { name: "Message" }), "/");

    expect(
      await screen.findByRole("listbox", { name: "Slash command suggestions" }),
    ).toBeInTheDocument();
    expect(await screen.findByText("/plan", { exact: false })).toHaveTextContent(
      "/plan (Plan Mode Non-Interactive)",
    );
  });

  it("shows built-in and project badges on slash command suggestions", async () => {
    const user = userEvent.setup();
    vi.mocked(searchSlashCommands).mockResolvedValue([
      {
        name: "/new",
        description: "Start a fresh session",
        kind: "local_command",
      },
      {
        name: "/review",
        description: "Review recent changes",
        kind: "command",
      },
    ]);
    renderComposer();

    await user.type(screen.getByRole("textbox", { name: "Message" }), "/");

    await screen.findByRole("listbox", {
      name: "Slash command suggestions",
    });
    await waitFor(() => expect(screen.getAllByRole("option")).toHaveLength(2));
    const builtInBadge = await screen.findByText("built-in");
    const projectBadge = await screen.findByText("project");
    expect(builtInBadge.closest('[data-kind="built-in"]')).not.toBeNull();
    expect(projectBadge.closest('[data-kind="project"]')).not.toBeNull();
  });

  it("loads slash commands beyond the old eight-item cap into the anchored popup", async () => {
    const user = userEvent.setup();
    const commands = Array.from({ length: 12 }, (_, index) => ({
      name: `/command-${index + 1}`,
      description: `Command ${index + 1}`,
      kind: "local_command" as const,
    }));
    vi.mocked(searchSlashCommands).mockResolvedValue(commands);
    renderComposer();

    await user.type(screen.getByRole("textbox", { name: "Message" }), "/");

    const listbox = await screen.findByRole("listbox", {
      name: "Slash command suggestions",
    });
    await waitFor(() =>
      expect(searchSlashCommands).toHaveBeenCalledWith("", 200),
    );
    expect(listbox.closest("[data-composer]")).not.toBeNull();
    await waitFor(() =>
      expect(screen.getAllByRole("option")).toHaveLength(commands.length),
    );
    expect(screen.getByText("/command-12", { exact: false })).toBeInTheDocument();
  });
});

describe("Composer paste snippets", () => {
  beforeEach(() => {
    resetFileExistenceForTest();
    resetSkillCatalogForTest();
    vi.useRealTimers();
    const emptyFileIndex = {
      ...FILE_INDEX_METADATA,
      scan_status: "ready" as const,
      is_stale: false,
      file_count: 0,
      error: null,
    };
    vi.mocked(searchFileMentions).mockResolvedValue({ ...emptyFileIndex, items: [] });
    vi.mocked(searchMentions).mockResolvedValue({ ...emptyFileIndex, items: [] });
    vi.mocked(searchSkillMentions).mockResolvedValue({ items: [] });
    vi.mocked(searchSlashCommands).mockResolvedValue([]);
  });

  afterEach(() => {
    window.localStorage.removeItem(PASTE_SNIPPET_LIMIT_STORAGE_KEY);
    vi.restoreAllMocks();
  });

  function pasteText(target: HTMLElement, text: string): boolean {
    return fireEvent.paste(target, {
      clipboardData: { items: [], getData: (type: string) => (type === "text/plain" ? text : "") },
    });
  }

  function pasteCards(): HTMLElement[] {
    return screen.queryAllByTestId("paste-snippet-card");
  }

  it("turns a paste over 100 characters into a snippet card above the input (AC1)", async () => {
    const user = userEvent.setup();
    const { container } = renderComposer();
    const textbox = screen.getByRole("textbox", { name: "Message" });
    await user.type(textbox, "typed");

    let notCancelled = true;
    act(() => {
      notCancelled = pasteText(textbox, "x".repeat(101));
    });

    expect(notCancelled).toBe(false);
    expect(textbox).toHaveValue("typed");
    const row = screen.getByRole("group", { name: "Pasted snippets" });
    expect(pasteCards()).toHaveLength(1);
    expect(row).toContainElement(pasteCards()[0]);
    const inputRow = container.querySelector("[data-composer-input-row]");
    expect(inputRow).toContainElement(row);
    expect(row.compareDocumentPosition(textbox) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("leaves a paste of 100 characters or less to the browser (AC2)", () => {
    renderComposer();
    const textbox = screen.getByRole("textbox", { name: "Message" });

    expect(pasteText(textbox, "y".repeat(100))).toBe(true);
    expect(pasteCards()).toHaveLength(0);
    expect(screen.queryByRole("group", { name: "Pasted snippets" })).not.toBeInTheDocument();
  });

  it.each([
    ["Ctrl", { ctrlKey: true }],
    ["Cmd", { metaKey: true }],
  ] as const)("keeps a long paste inline after %s+Shift+V (AC3)", (_label, modifier) => {
    renderComposer();
    const textbox = screen.getByRole("textbox", { name: "Message" });

    fireEvent.keyDown(textbox, { key: "V", shiftKey: true, ...modifier });
    expect(pasteText(textbox, "z".repeat(500))).toBe(true);
    expect(pasteCards()).toHaveLength(0);

    let notCancelled = true;
    act(() => {
      notCancelled = pasteText(textbox, "z".repeat(500));
    });
    expect(notCancelled).toBe(false);
    expect(pasteCards()).toHaveLength(1);
  });

  it("keeps a long paste inline after Ctrl+Shift+V on a non-Latin layout (AC3)", () => {
    renderComposer();
    const textbox = screen.getByRole("textbox", { name: "Message" });

    fireEvent.keyDown(textbox, { key: "М", code: "KeyV", shiftKey: true, ctrlKey: true });
    expect(pasteText(textbox, "z".repeat(500))).toBe(true);
    expect(pasteCards()).toHaveLength(0);
  });

  it("ignores a stale Ctrl+Shift+V older than the bypass window (AC3)", () => {
    const now = vi.spyOn(Date, "now").mockReturnValue(10_000);
    renderComposer();
    const textbox = screen.getByRole("textbox", { name: "Message" });

    fireEvent.keyDown(textbox, { key: "v", shiftKey: true, ctrlKey: true });
    now.mockReturnValue(11_500);
    act(() => {
      pasteText(textbox, "z".repeat(500));
    });
    expect(pasteCards()).toHaveLength(1);
  });

  it("shows preview and size, opens the full text and removes the card (AC4)", async () => {
    const user = userEvent.setup();
    renderComposer();
    const textbox = screen.getByRole("textbox", { name: "Message" });
    const content = `\nfirst line of the log\n${"line\n".repeat(30)}tail`;

    act(() => {
      pasteText(textbox, content);
    });

    const card = pasteCards()[0];
    expect(card).toHaveTextContent("first line of the log");
    expect(card).toHaveTextContent(`${content.length} characters, 33 lines`);

    await user.click(screen.getByRole("button", { name: "View pasted text" }));
    const dialog = await screen.findByRole("dialog", { name: "Pasted text" });
    expect(screen.getByTestId("paste-snippet-full-text").textContent).toBe(content);
    await user.keyboard("{Escape}");
    await waitFor(() => expect(dialog).not.toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: "Remove pasted text" }));
    expect(pasteCards()).toHaveLength(0);
    expect(textbox).toHaveFocus();
  });

  it("sends typed text followed by the pasted_text block (AC5)", async () => {
    const user = userEvent.setup();
    const { onSubmit } = renderComposer();
    const textbox = screen.getByRole("textbox", { name: "Message" });
    const content = "const a = b < c && d > e;\n".repeat(6);

    await user.type(textbox, "Explain this");
    act(() => {
      pasteText(textbox, content);
    });
    await user.click(screen.getByRole("button", { name: "Send message" }));

    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    const { text } = onSubmit.mock.calls[0][0] as { text: string };
    expect(text.startsWith("Explain this\n\n")).toBe(true);
    expect(text.endsWith(`<pasted_text index="1">\n${content}\n</pasted_text>`)).toBe(true);
    await waitFor(() => expect(pasteCards()).toHaveLength(0));
  });

  it("sends a snippet-only message (AC5)", async () => {
    const { onSubmit } = renderComposer();
    const textbox = screen.getByRole("textbox", { name: "Message" });
    const content = "s".repeat(150);

    act(() => {
      pasteText(textbox, content);
    });
    fireEvent.keyDown(textbox, { key: "Enter" });

    await waitFor(() => expect(onSubmit).toHaveBeenCalledWith({
      text: `<pasted_text index="1">\n${content}\n</pasted_text>`,
      images: [],
    }));
  });

  it("includes snippets in a queued follow-up (AC5)", async () => {
    const user = userEvent.setup();
    const { onSubmit } = renderComposer({
      inputEnabled: false,
      isProcessing: true,
      canQueueFollowUp: true,
    });
    const textbox = screen.getByRole("textbox", { name: "Message" });
    const content = "q".repeat(120);

    await user.type(textbox, "after this");
    act(() => {
      pasteText(textbox, content);
    });
    fireEvent.keyDown(textbox, { key: "Enter" });
    fireEvent.keyDown(textbox, { key: "Enter" });

    await waitFor(() => expect(onSubmit).toHaveBeenCalledWith({
      text: `after this\n\n<pasted_text index="1">\n${content}\n</pasted_text>`,
      images: [],
      followUpDelivery: "checkpoint",
    }));
  });

  it("rejects shell commands with pasted snippets and keeps shell-mode pastes inline", async () => {
    const user = userEvent.setup();
    const { onSubmit } = renderComposer();
    const textbox = screen.getByRole("textbox", { name: "Message" });

    act(() => {
      pasteText(textbox, "p".repeat(200));
    });
    await user.type(textbox, "!ls");
    expect(pasteText(textbox, "p".repeat(200))).toBe(true);
    expect(pasteCards()).toHaveLength(1);

    fireEvent.keyDown(textbox, { key: "Enter" });
    expect(await screen.findByText("Shell commands cannot include pasted snippets.")).toBeInTheDocument();
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("follows the stored limit, and 0 turns snippets off (AC6)", () => {
    window.localStorage.setItem(PASTE_SNIPPET_LIMIT_STORAGE_KEY, "10");
    renderComposer();
    const textbox = screen.getByRole("textbox", { name: "Message" });

    let notCancelled = true;
    act(() => {
      notCancelled = pasteText(textbox, "a".repeat(20));
    });
    expect(notCancelled).toBe(false);
    expect(pasteCards()).toHaveLength(1);

    window.localStorage.setItem(PASTE_SNIPPET_LIMIT_STORAGE_KEY, "0");
    expect(pasteText(textbox, "a".repeat(500))).toBe(true);
    expect(pasteCards()).toHaveLength(1);
  });

  it("keeps multiple snippets in paste order and sends them all (AC7)", async () => {
    const user = userEvent.setup();
    const { onSubmit } = renderComposer();
    const textbox = screen.getByRole("textbox", { name: "Message" });
    const first = `first ${"1".repeat(120)}`;
    const second = `second ${"2".repeat(120)}`;
    const third = `third ${"3".repeat(120)}`;

    act(() => {
      pasteText(textbox, first);
    });
    act(() => {
      pasteText(textbox, second);
    });
    act(() => {
      pasteText(textbox, third);
    });
    expect(pasteCards()).toHaveLength(3);

    await user.click(within(pasteCards()[1]).getByRole("button", { name: "Remove pasted text" }));
    expect(pasteCards()).toHaveLength(2);
    expect(pasteCards()[0]).toHaveTextContent("first");
    expect(pasteCards()[1]).toHaveTextContent("third");

    await user.type(textbox, "compare");
    await user.click(screen.getByRole("button", { name: "Send message" }));

    await waitFor(() => expect(onSubmit).toHaveBeenCalledWith({
      text: `compare\n\n<pasted_text index="1">\n${first}\n</pasted_text>\n<pasted_text index="2">\n${third}\n</pasted_text>`,
      images: [],
    }));
  });

  function pasteCard(textbox: HTMLElement, label: string) {
    act(() => {
      pasteText(textbox, `${label} ${"x".repeat(120)}`);
    });
  }

  it("removes the most recent snippet on each double Escape and keeps typed text", async () => {
    const user = userEvent.setup();
    renderComposer();
    const textbox = screen.getByRole("textbox", { name: "Message" });
    await user.type(textbox, "keep me");
    pasteCard(textbox, "first");
    pasteCard(textbox, "second");

    await user.keyboard("{Escape}");
    expect(pasteCards()).toHaveLength(2);
    await user.keyboard("{Escape}");
    expect(pasteCards()).toHaveLength(1);
    expect(pasteCards()[0]).toHaveTextContent("first");

    await user.keyboard("{Escape}");
    expect(pasteCards()).toHaveLength(1);
    await user.keyboard("{Escape}");
    expect(pasteCards()).toHaveLength(0);
    expect(textbox).toHaveValue("keep me");
    expect(textbox).toHaveFocus();
  });

  it("ignores slow, interrupted and held Escape presses", () => {
    const now = vi.spyOn(Date, "now").mockReturnValue(10_000);
    renderComposer();
    const textbox = screen.getByRole("textbox", { name: "Message" });
    pasteCard(textbox, "first");

    fireEvent.keyDown(textbox, { key: "Escape" });
    fireEvent.keyDown(textbox, { key: "Escape", repeat: true });
    now.mockReturnValue(10_501);
    fireEvent.keyDown(textbox, { key: "Escape" });
    fireEvent.keyDown(textbox, { key: "a" });
    fireEvent.keyDown(textbox, { key: "Escape" });
    expect(pasteCards()).toHaveLength(1);

    fireEvent.keyDown(textbox, { key: "Escape" });
    expect(pasteCards()).toHaveLength(0);
  });

  it("does not count the Escape that closes a suggestion menu", async () => {
    const user = userEvent.setup();
    renderComposer();
    const textbox = screen.getByRole("textbox", { name: "Message" });
    pasteCard(textbox, "first");
    vi.mocked(searchSkillMentions).mockResolvedValue({
      items: [{ name: "writer", description: "Write prose", path: ".agents/skills/writer/SKILL.md" }],
    });
    await user.type(textbox, "$w");
    expect(await screen.findByRole("listbox", { name: "Skill suggestions" })).toBeInTheDocument();

    await user.keyboard("{Escape}{Escape}");
    expect(screen.queryByRole("listbox", { name: "Skill suggestions" })).not.toBeInTheDocument();
    expect(pasteCards()).toHaveLength(1);
    await user.keyboard("{Escape}");
    expect(pasteCards()).toHaveLength(0);
  });

  it.each([
    ["Ctrl", { ctrlKey: true }],
    ["Cmd", { metaKey: true }],
  ] as const)("undoes snippet pastes with %s+Z, newest first, then leaves undo to the browser", (_label, modifier) => {
    renderComposer();
    const textbox = screen.getByRole("textbox", { name: "Message" });
    pasteCard(textbox, "first");
    pasteCard(textbox, "second");

    expect(fireEvent.keyDown(textbox, { key: "z", code: "KeyZ", ...modifier, shiftKey: true })).toBe(true);
    expect(pasteCards()).toHaveLength(2);
    expect(fireEvent.keyDown(textbox, { key: "z", code: "KeyZ", ...modifier })).toBe(false);
    expect(pasteCards()).toHaveLength(1);
    expect(pasteCards()[0]).toHaveTextContent("first");
    expect(fireEvent.keyDown(textbox, { key: "z", code: "KeyZ", ...modifier })).toBe(false);
    expect(pasteCards()).toHaveLength(0);
    expect(fireEvent.keyDown(textbox, { key: "z", code: "KeyZ", ...modifier })).toBe(true);
  });

  function chooseFiles(...names: string[]) {
    fireEvent.change(document.querySelector('input[name="file-upload"]')!, {
      target: { files: names.map((name) => new File(["binary"], name)) },
    });
  }

  it("undoes the newest file selection or paste with Cmd+Z", () => {
    renderComposer();
    const textbox = screen.getByRole("textbox", { name: "Message" });
    const undo = () => fireEvent.keyDown(textbox, { key: "z", code: "KeyZ", metaKey: true });
    chooseFiles("a.pdf");
    pasteCard(textbox, "first");
    chooseFiles("b.pdf", "c.png");

    expect(undo()).toBe(false);
    expect(screen.queryByText("b.pdf")).not.toBeInTheDocument();
    expect(screen.queryByText("c.png")).not.toBeInTheDocument();
    expect(pasteCards()).toHaveLength(1);
    expect(undo()).toBe(false);
    expect(pasteCards()).toHaveLength(0);
    expect(screen.getByText("a.pdf")).toBeInTheDocument();
    expect(undo()).toBe(false);
    expect(screen.queryByText("a.pdf")).not.toBeInTheDocument();
    expect(undo()).toBe(true);
  });

  it("undoes typing, not the attachment, once the draft changed after choosing a file", async () => {
    const user = userEvent.setup();
    renderComposer();
    const textbox = screen.getByRole("textbox", { name: "Message" });
    chooseFiles("a.pdf");
    await user.type(textbox, "hi");

    expect(fireEvent.keyDown(textbox, { key: "z", code: "KeyZ", metaKey: true })).toBe(true);
    expect(screen.getByText("a.pdf")).toBeInTheDocument();
  });

  it("detaches files and snippets newest first on each double Escape", async () => {
    const user = userEvent.setup();
    renderComposer();
    const textbox = screen.getByRole("textbox", { name: "Message" });
    pasteCard(textbox, "first");
    chooseFiles("a.pdf", "b.pdf");
    await user.type(textbox, "keep me");

    await user.keyboard("{Escape}");
    expect(screen.getByText("b.pdf")).toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(screen.queryByText("b.pdf")).not.toBeInTheDocument();
    expect(screen.getByText("a.pdf")).toBeInTheDocument();
    await user.keyboard("{Escape}{Escape}");
    expect(screen.queryByText("a.pdf")).not.toBeInTheDocument();
    expect(pasteCards()).toHaveLength(1);
    await user.keyboard("{Escape}{Escape}");
    expect(pasteCards()).toHaveLength(0);
    expect(textbox).toHaveValue("keep me");
  });

  it("matches the undo letter, not its position, except on non-Latin layouts", () => {
    renderComposer();
    const textbox = screen.getByRole("textbox", { name: "Message" });
    pasteCard(textbox, "first");

    // AZERTY: W sits where QWERTY has Z.
    expect(fireEvent.keyDown(textbox, { key: "w", code: "KeyZ", ctrlKey: true })).toBe(true);
    expect(pasteCards()).toHaveLength(1);
    expect(fireEvent.keyDown(textbox, { key: "z", code: "KeyW", ctrlKey: true })).toBe(false);
    expect(pasteCards()).toHaveLength(0);

    pasteCard(textbox, "second");
    expect(fireEvent.keyDown(textbox, { key: "я", code: "KeyZ", ctrlKey: true })).toBe(false);
    expect(pasteCards()).toHaveLength(0);
  });

  it("leaves undo to the browser once the text changed after the paste", async () => {
    const user = userEvent.setup();
    renderComposer();
    const textbox = screen.getByRole("textbox", { name: "Message" });
    pasteCard(textbox, "first");
    await user.type(textbox, "a{Backspace}");

    expect(fireEvent.keyDown(textbox, { key: "z", code: "KeyZ", ctrlKey: true })).toBe(true);
    expect(pasteCards()).toHaveLength(1);
  });
});
