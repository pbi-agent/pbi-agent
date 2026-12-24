# Desktop control on Linux: handoff

Written 2026-12-24 on Windows, for the session that adds a Linux driver to the `computer` tool. **No Linux code exists yet, and nothing here was run on Linux.**

How far to trust a line:
- **[ours]**: in our code or measured by us on macOS or Windows.
- **[cua]**: read in trycua/cua's code, docs or commits. Not checked by us. Several of its Windows claims did not hold on our PC, so measure before you copy.
- **[idea]**: a proposal.

Read first: `AGENTS.md`, `computer.md` in this folder (decisions and macOS/Windows pitfalls), `src/pbi_agent/computer/driver.py` (the contract), then `windows/driver.py` as the closest example.

## 1. First hour

1. Find out what this machine is. Everything below depends on it:
   ```bash
   echo "$XDG_SESSION_TYPE $XDG_CURRENT_DESKTOP DISPLAY=$DISPLAY WAYLAND_DISPLAY=$WAYLAND_DISPLAY"
   gdbus call --session --dest org.a11y.Bus --object-path /org/a11y/bus --method org.a11y.Bus.GetAddress
   gsettings get org.gnome.desktop.interface toolkit-accessibility
   xprop -root _NET_SUPPORTED _NET_CLIENT_LIST_STACKING
   ```
2. Get cua to read, not to copy blindly (MIT, commit `0c90e01d6f`): `https://github.com/trycua/cua`, folder `libs/cua-driver/rust`.
3. Settle section 8 with the user, above all X11 or Wayland first.
4. Run the simulated tests before any change. They pass on every system: `HOME="$(mktemp -d)" uv run pytest tests/computer`.

## 2. What exists and stays as it is [ours]

- `tools/computer.py` → `session.py` (one helper process per turn, JSON lines) → `helper.py` → `Engine` → `Driver`.
- `Engine` holds every rule: screenshots and coordinates, refs, names, block list, stop, settling. A driver only looks and acts. Do not put rules in the driver or platform checks in the engine.
- Coordinates are global desktop units and go through the really captured rect, never through a scale factor.
- The helper starts with `python -P` and full paths, holds a file lock (one controller per user; `fcntl` branch exists) and ends when its input closes.
- Off by default, attended runs only, no approval prompt. So **stopping must always work**.

### Where Linux has to be plugged in

| Place | Today | Needed |
| --- | --- | --- |
| `computer/__init__.py` `is_supported` | `darwin`, `win32` | `linux` with a graphical session. SSH, containers and the Docker sandbox stay off |
| `computer/helper.py` `main` | `darwin`, else Windows | a third branch: `linux/app.py` with `run` and `request_missing` |
| `computer/linux/` | missing | `app.py`, `driver.py` and parts as in `windows/` |
| `session.py` `permission_message` | macOS wording | Linux wording, for example accessibility is off |
| `tools/computer.py` `_COMMAND_KEY` | `win` or `cmd` | `super`, and `ctrl+s` as the example |
| `actions.py` | `super`, `win`, `meta` all mean `cmd` | works, the driver maps `cmd` to Super |
| `DEFAULT_BLOCKED_APPS` | macOS and Windows names | add password and keyring tools, for example Seahorse and KWalletManager |
| `cli/config.py`, `cli/guides/config.computer*.md`, `ComputerSettingsSection.tsx`, `docs/computer-use.md` | "macOS and Windows" | name Linux and its limits. Then `web:build`, `docs:build`, `tests/cli/test_doc.py` |
| `.github/workflows/tests.yml` | Windows job runs live tests | live tests on Ubuntu under Xvfb with a window manager |

## 3. What this project learned the hard way [ours]

These cost the most time. They hold on any system.

1. **"ok" must mean the app reacted.** Nearly every bug on Windows was a false success: the control looked changed, the app was never told. Reading the value back proves nothing, because it reads what was just written. Test against a program that prints what it hears.
2. **The accessible action is not always the click.** It opened files instead of selecting them (Explorer), did nothing (LibreOffice `Select`), blocked until a dialog closed (Windows Forms), or did nothing on something already selected (web tabs). Decide per toolkit, by measuring.
3. **When unsure, return `False` or raise.** The engine then clicks with the pointer, or the model gets an honest error.
4. **Never fetch a whole tree in one call.** Paint has a list without end; one call hung the app for good. Walk step by step, with a deadline and a stop check at each step, and put the rest of long lists last. Reuse the shape of `windows/elements.py` (`Scan`, `_walk`).
5. **When `set` falls back to typing, refuse every control character.** `"Hi\n"` pressed Enter in a web editor, which could have sent a message, and reported success.
6. **Keep one route for a sequence of input.** Mixing posted and real keys let text overtake Ctrl+A.
7. **Borrow the front politely:** only if allowed, wait until the user is idle, act, give the front and pointer back. If the user has taken over, leave everything. Do not count our own input as the user's. Keep the front while a menu is open, or it closes.
8. **An app that starts must not take the front.**
9. **Give each kind of block its own message:** locked, permission prompt, elevated app. Never work around them.
10. **Find a running app by a stable ID**, not only by its display name, or every call opens another copy.
11. **Scale bugs hide on a 100 % display.** Clicks were 20 % off in apps the system enlarges. Test at 100, 125 and 200 %, on several displays, one of them at negative or non-zero coordinates.
12. **Take pictures of a covered window without showing what covers it.** Blocked windows must never leak into a picture.

## 4. Linux facts to design with [cua]

Files are under `crates/platform-linux/src` unless noted. Start with `Skills/cua-driver/LINUX.md`; it is candid about limits.

### Accessibility (AT-SPI over D-Bus)

- Lives on the session bus. Outside the session, or with `toolkit-accessibility` off, every tree is empty. Tell "no bus" apart from "no elements".
- **Reading can crash Qt 5 apps:** its bridge fails on `Properties.GetAll`. Use single `Get` calls. Generic D-Bus proxies with caching do `GetAll` on their own (`atspi/native.rs:820`).
- **`EditableText` answers "true" even when nothing was inserted** (Firefox). Read back, and expect a false success anyway.
- `InsertText` counts differently: bytes in GTK 3, UTF-16 units in Qt. A wrong count drops text or adds garbage (`native.rs:5258`). `SetTextContents` avoids the count.
- **GTK 3:** an action that opens a modal dialog blocks all accessibility until it closes, and the first key then freezes the app for good. A pointer click is safe (`native.rs:6466`). The same trap as Windows Forms.
- **GTK 4** gives screen positions as (0,0). Use window positions plus the window's origin and `_GTK_FRAME_EXTENTS` (its invisible shadow).
- GTK 4 puts a `label` inside each `button`; an action on the label does nothing.
- Chromium and Electron build their tree only after someone asks (about 1.5 s, then more). Our `wake_page` idea fits.
- `activate` on an entry does not always move the focus into it.
- Closed menus are described by GTK 3 and Qt, so an item can be run without opening the menu.
- LibreOffice: our Windows findings (typing instead of setting, `Select` ignored) may not hold here. Measure again.

### X11

- Windows: `_NET_CLIENT_LIST_STACKING`, `_NET_WM_PID`, `WM_TRANSIENT_FOR`; menus are override-redirect windows. Tk, Java and Wine set no PID; the X-Resource extension can tell it.
- Pictures: the Composite backing pixmap (`NameWindowPixmap`) shows covered windows. Without a compositor, covered parts are missing. While locked, it returns the last old picture, so check the lock first.
- Input: **`XSendEvent` is ignored by many toolkits** (GTK, Qt, LibreOffice, Chromium for keys; xterm). `XTEST` is real input, but goes only to whatever has the focus or lies under the pointer.
- A second pointer and keyboard (XInput2 "MPX" with `/dev/uinput`) reach background windows without touching the user's. Price: needs uinput rights; **removing such a device crashes running Qt 6.5+ apps**, and Chrome drops the user's own typing while it exists.
- After activating a window, wait until the app itself is ready, not only the window manager, or the first keys get lost (`x11_focus_ready.rs`: `_NET_WM_PING`, then a pause).
- Characters missing on the layout need a borrowed key code (`ChangeKeyboardMapping`). Restoring it too early garbles text; accents can overtake letters (`Größe` → `Görße`) (`x11_text_plan.rs`).
- An open menu or completer grabs the keyboard.

### Wayland

- By design no app may see other windows or send them input. There is no common way; each desktop needs its own:

| Desktop | Windows and pictures | Input |
| --- | --- | --- |
| Sway and other wlroots | `foreign-toplevel`, `wlr-screencopy` | virtual pointer and keyboard protocols |
| GNOME | a Shell extension of cua's own | portal RemoteDesktop with libei; user consents once |
| KDE | KWin D-Bus where allowed | the same portal and libei |
| Hyprland, niri | own IPC each | plugin, or foreground only |

- Background raw input is not possible on a standard compositor. AT-SPI actions still work.
- Apps under XWayland can be handled partly as on X11.
- The portal shows a dialog. Only the user may accept it. Store the restore token.

### Safety

- Lock: `org.freedesktop.ScreenSaver` and relatives `GetActive`, plus logind `LockedHint`, for the right session (`screen_lock.rs`).
- Refuse all input while a polkit, keyring, pinentry or ssh-askpass window shows (`security_prompt.rs`). GNOME draws its own inside the Shell, so it is not in the window list.
- Root apps are not shielded on X11 as administrator apps are on Windows. Refusing them is our decision to make.

## 5. Proposed scope [idea]

**First version: X11 (and XWayland apps where they work), foreground input with polite borrowing, AT-SPI for everything that can stay in the background.** On a pure Wayland session, report "not supported here" with the reason, instead of half working.

Why: X11 covers windows, pictures, input and CI under Xvfb with one set of calls. Wayland needs one backend per desktop. If the user's machine runs Wayland only, start with that one desktop instead and keep the same module split.

Leave out at first: MPX and uinput (crash risk, device rights), compositor plugins, a second cursor, recording.

### Driver methods on X11

| Method | Likely way |
| --- | --- |
| `missing_permissions` | names what is missing, such as the accessibility bus |
| `locked` | screensaver and logind; raise a message of its own for a password prompt |
| `apps`, `windows`, `current` | EWMH list, PID, `/proc/<pid>/exe`, desktop entry names |
| `open_app` | desktop entries (`gio launch` or D-Bus activation); match a running one by `StartupWMClass` or desktop file ID; keep the front |
| `displays` | RandR |
| `capture`, `area`, `prepare` | Composite pixmap; menus and dialogs pasted on top as in `windows/driver.py`; black out blocked windows on a full display |
| `search`, `refresh` | step-by-step AT-SPI walk |
| `press`, `focus`, `set_value`, `select_content` | AT-SPI, with rules per toolkit; `False` when only real input works |
| `click`, `drag`, `scroll`, `key`, `type_text` | XTEST after borrowing the front; check before each key that it is still in front |
| `begin`, `end`, `close` | stop banner and Esc through XInput2 raw events; idle time from the XScreenSaver extension; own input must not count |

### Libraries

Windows uses `ctypes` for system calls and one small dependency for COM. The same style fits: `ctypes` on libX11, libXtst, libXext, libXcomposite, libXrandr, libXss, libXi, with every function declared once (`windows/win32.py`), and one small pure-Python D-Bus library. **Not chosen yet.** Compare current releases, licence, typing and synchronous use; make sure it can avoid `GetAll`. PyGObject is heavy for a CLI and usually comes from the distribution, not from PyPI. pyatspi has the same problem. Add it as `; sys_platform == 'linux'`.

## 6. Steps, each finished before the next

1. **Skeleton:** `is_supported`, helper branch, `--status`, driver that lists windows and takes pictures. Done when `list_apps` and `screenshot` work and covered windows are right.
2. **Foreground input:** click, type, keys, scroll, drag, borrowing, stop with Esc, lock check. Done when a test program confirms the exact pixel and the exact text, with accents, on a non-US layout.
3. **AT-SPI reading:** `find`, names, `wait`. Done when a huge page and a stuck app both stay within the time limit, and a Qt 5 app survives.
4. **Acting by name:** `press` and `set`, measured one by one in GTK 3, GTK 4, Qt 5, Qt 6, Tk, LibreOffice, Firefox, Chrome and Electron. Done when the app reports it, not only when the control shows it.
5. **Politeness and safety:** starting apps, giving the front back, password prompts, block list, several displays and scales.
6. **Texts, docs, CI**, then Wayland as a project of its own.

## 7. Testing

- **Simulated:** `tests/computer/fake_windows.py` checks each call against the declared ctypes types and runs on every system. Do the same for X11 and AT-SPI. A wrong assumption in the fake hides the bug, so correct the fake whenever a live run disagrees.
- **Live:** copy the pattern of `windows_app.py` and `test_windows_live.py`: a small program that prints JSON for what reaches it. For CI: Xvfb, a session bus (`dbus-run-session`) and a real window manager; EWMH calls fail without one.
- **Traps we fell into:**
  - A new test window is in front, so a background test passes for the wrong reason. Start another window first.
  - The user's own mouse disturbs live runs. Say before a run that windows will move, and keep it short.
  - Run live tests alone. Heavy load beside them changes timing.
  - Sampling too soon after a change looks like a stale picture.
  - Look at the picture, too. In LibreOffice the reported value was wrong while the screen was right, and the other way round.
  - Close only what the test started, by process ID.
- Some tests outside `computer` fail now and then on Windows, on master too. Do not assume the same list on Linux; take a baseline first.

## 8. To decide with the user

1. X11 or Wayland first? What does their own machine run?
2. Is "foreground only, except for AT-SPI actions" fine as a first version? cua's route for real background input can crash Qt apps.
3. Which D-Bus library, and is one new dependency acceptable?
4. Should `computer` be on for Linux as soon as it works on X11, or stay marked experimental?
5. Refuse apps that run as root?

## 9. How to work here

- Brief answers, outcome first. Explain the approach before larger edits.
- **Commit, push or open a PR only when asked.** Downloads and installs (LibreOffice, test apps, packages) need a yes first.
- After each batch: `bun run quality:ci --base HEAD`, Ruff, basedpyright and the relevant tests with a scratch `HOME`.
- Report skipped, failed and unverified checks as such. Keep `TODO.md`, `computer.md` and this file current; delete parts of this file as they become code.

## 10. State at handoff

- Branch `feat/computer-batches-set-browser-drag`: Windows and macOS work, committed. It must be **pushed** before another machine can see it.
- Open on macOS, **the user checks this on their Mac Mini, leave it alone on Linux**: `set` types into fields there, so check Enter and Tab in its text (section 3, point 5). Also run a quick check of the small shared changes: `Driver.area` and out-of-view elements.
- Open on Windows: the message for an administrator prompt was only simulated.
