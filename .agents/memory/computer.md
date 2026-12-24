# Desktop control (`computer` tool)

Added 2026-12-22. Code in `src/pbi_agent/computer/`, tool in `tools/computer.py`, user docs in `docs/computer-use.md`.

## Decisions [verified 2026-12-22]
- Off by default. Only the user's own model profile (or `run --allowed-tools`) turns it on; project commands can drop it, never add it. Attended runs only: web chat and `pbi-agent run`. No approval prompt (user decision), so stopping must always work.
- Limits live in `config.json` under `computer` (`full_screen`, `blocked_apps`), not in the profile. User approved: permissions belong to the launching app, public macOS APIs only, editable blocked list, screenshots kept under normal retention.
- One helper process per turn (`python -m pbi_agent.computer.helper`, JSON lines), because AppKit needs its own main thread and a killed helper must not hurt pbi-agent. A file lock allows one controller per user. `SERIAL_TOOLS` runs all calls of a response in order.
- The helper starts with `python -P`: with plain `-m`, a `json.py` in the user's project would run inside it. Windows programs and type libraries use full System32 paths for the same reason.
- `Engine` holds every rule and is platform-neutral; drivers only act and look. Coordinates are pixels of the last screenshot and go through the really captured rect, never through a display scale factor.
- Text read from the screen reaches the model only inside `<screen_text>`, escaped.
- Every input and picture is checked against the block list right before and after, because a window can turn into a blocked page (another tab) at any time. A ref counts only in the window it was found in. Text goes only to a window the agent has seen or named.
- The web UI title ends with a zero-width space (`OWN_TITLE`, `webapp/index.html`). That is how its window is recognised in any browser and language, without blocking folders or editors named pbi-agent. WebKit keeps the character. [verified 2026-12-22]
- The user's stop is final for the turn, inside the helper too. The helper runs in a session of its own, so Ctrl-C or a closed terminal cannot kill it half-way; it ends when its input closes and first puts windows back.

- `name` settles the screen before it searches, or "Next" twice would press the same button. Exact names only; controls win over labels, those over menu commands; a part inside a match (the field in a combo box) does not count as a second one. [verified 2026-12-24]
- `set` types over text fields on macOS, because apps miss a value written through accessibility; Windows uses UI Automation values. Any other value than asked stops the batch. Screen text never goes into error messages. [verified 2026-12-24]

## macOS pitfalls [verified 2026-12-22]
- Background mouse events need `NSEvent.mouseEvent…windowNumber` plus `CGEventPostToPid`; bare `CGEvent`s carry no window and are ignored.
- Inactive apps ignore shortcuts, so the matching menu item is pressed. Document commands (Save, Export) are disabled while an app is inactive: `focus.in_front` brings it forward for a moment, only with `full_screen` on and the user idle.
- Attach Unicode text to key events only when typing: on shortcuts it breaks menu matching. Keys go through the real layout (tested on AZERTY).
- Full-screen shortcuts must press and release the real modifier keys, or macOS thinks Control is still held and Esc stops working.
- Chromium stops drawing and describing a page once fully covered. The window is raised or moved until 8 px show, and put back when the turn ends.
- Never dump the Apple menu in tests: it lists the user's recent files.
- Privacy & Security sub-pages carry their own window title ("Full Disk Access"), so titles come from the pane's own string tables in all languages. Bluetooth and Focus share a title and count as blocked too. The sidebar selection lags behind the page: do not rely on it.
- Password managers show floating panels above layer 0; full-screen pictures must leave those out as well.
- Windows on another Space, including behind a full-screen game, are invisible to the window list.
- Keys posted to an inactive app go to its main window, whatever window number the event carries; menus and cmd+a do too. `MacDriver._own_window` first sets `AXMain` on the target, or refuses while the user works in another window of that app.
- Two windows of the same size can only be told apart by title: the public window list has no link to accessibility windows. Apps describe a longer title ("Docs - Google Chrome") than the window server ("Docs").
- An app's own windows cover each other too. macOS keeps moved windows below the menu bar, so gaps are looked for in `NSScreen.visibleFrame` only, and the place the window really took is what gets restored.
- `AXFocusedApplication` often fails (-25204), so key presses are checked against every floating panel instead.
- Test scripts need a run loop turn before `NSWorkspace.frontmostApplication` is current. `chrome --new-window` brings Chrome to the front.
- Web sliders accept `AXValue` without error and ignore it, native steppers have none: both move by `AXIncrement`/`AXDecrement`. Chromium reports a new focus late, so poll. A closed web drop-down takes the first letters of an option; a native one lists its options only while open. [verified 2026-12-24]
- With the screen locked, apps describe no windows: live checks need it unlocked. [verified 2026-12-24]

## Windows
- Used for real on Windows 11, see `MEMORY.md` 2026-12-23. `PrintWindow` returns no transparency, so a browser menu's shadow comes out black. In manual full-screen tests, block the user's own apps first: a click can bring one of them forward and the next key goes there. Written against documented Win32/UI Automation and Chromium, WebRTC and PowerToys sources; `tests/computer/fake_windows.py` simulates the desktop and checks every call against the declared ctypes types. `test_windows_live.py` runs the real thing in the Windows CI job, where it passed. [verified 2026-12-23]
- Browsers drop keys while inactive and wheel messages where another app covers them; WPF, WinUI/Store and Windows Forms ignore posted clicks. Those are pressed through UI Automation or borrow the front. Background drags always use the real mouse: a posted drag could drop at the user's cursor.
- `SendInput` calls are atomic, pauses between them are not: position and click go in one call. UI Automation focuses what it presses unless `AutoSetFocus` is off. The taskbar counts as a cover for Chromium.
- Apps that Windows enlarges draw and count in their own pixels: `win32.units_of` switches the thread's DPI context.
- UI Automation changes Win32 and Windows Forms drop-downs without `CBN_SELCHANGE`, multiline edits without `EN_CHANGE`, and web editors without an `input` event, so reading the value back proves nothing. `controls.py` uses the controls' own messages; web editors are typed into. Chromium describes an editor like a `textarea`, except that it has child elements. [verified 2026-12-24]
- `Invoke` on Windows Forms returns only when the handler does, so a dialog blocks every search (0x80131505). Buttons get `BM_CLICK`, menu items posted clicks. Links miss some of those, so they and title bars get the real mouse. A system dialog that lost the focus swallows the first click or `Invoke` on a button, so it gets the button's `WM_COMMAND`. Never use `Invoke` in Windows Forms: with a dialog open, `FindAllBuildCache` can ignore `TransactionTimeout` and hang for minutes. An open menu's items count as part of the bar in UI Automation, but live in a window of their own. [verified 2026-12-24]
- Web number fields report a missing limit as 0 and show the user's decimal sign. WPF looks up options out of view through `ItemContainerPattern`. A field's length limit is unknown for web and WPF fields. On Windows, Chrome refuses remote debugging when `USERPROFILE` is changed; `HOME` alone does not isolate tests. [verified 2026-12-24]
- Compared with trycua/cua (0c90e01d6f). Theirs is not always right for us: posted clicks, double and right clicks and wheel do reach a background Chrome page here, and pen injection took the front from the user. Three displays at 100 and 125 % hit exactly; Calculator is pictured while covered, and pressing it, WPF or Chrome does not take the front. Later ideas are in `TODO.md`. [verified 2026-12-24]
- Messages must be posted in the DPI context of the target (`messages.post`), or Windows converts mouse positions a second time: 20 % off in an enlarged app at 125 %. [verified 2026-12-24]
- `Select` changes a list box or tab control without telling the program (Win32 and Windows Forms), so items get a posted click after `LB_SETTOPINDEX`. In Explorer `Invoke` is the double click. In Chromium, `Select` on something selected does nothing. Tk buttons have the class `Button` but hear no message; only the class of their window shows that they are Tk. [verified 2026-12-24]
- Never ask a native program for its whole tree in one call: Paint's colour dialog has a list without end. `elements.py` walks it step by step (same speed outside Chromium) and puts the rest of long lists last. Chromium is too slow for that (2,000 elements/s) and gets a condition instead: 24,000 elements take 0.5 s, not 4.6 s. [verified 2026-12-24]
- `GetAncestor(GA_ROOTOWNER)` ignores owners of windows that are not popups, such as Windows Forms dialogs; use `win32.belongs_to`. [verified 2026-12-24]
- `LockSetForegroundWindow` during a start keeps the new app behind (0 of 4,000 samples lost). Store apps can name themselves after their file (`mspaint.exe`), so a running one is matched by its AppUserModelID. The message for administrator prompts is only simulated. [verified 2026-12-24]

## Providers [verified 2026-12-22]
- Tool images: OpenAI Responses `detail: "original"`, Vertex/Gemini `functionResponse.parts[].inlineData`, Copilot needs `Copilot-Vision-Request` for replayed images too. Turns compact at 80 images. Click accuracy live: within 1 pt on GPT-6.3-Astra, Claude Haiku 5.5 (Copilot) and Gemini 4 Neon.
