---
title: 'Computer Use'
description: 'Let the agent see and control desktop apps on macOS and Windows.'
---

# Computer Use

With the `computer` tool, the agent can look at your screen and use the mouse and keyboard in any desktop app. It works on macOS and Windows and is off by default.

::: danger
Before first use, chat asks for permission separately from browser access. Allow or block applies to the whole session. For `pbi-agent run`, only pass `--allow-computer` with explicit consent. After approval the agent acts without asking again. Text on your screen, such as a web page or an email, can try to give the agent orders. pbi-agent tells the model to treat it as data, but a model can still be misled. Block the apps it must not touch, and watch it work.
:::

## Turn it on

1. In **Settings > Model Profiles**, edit a profile, select **computer** under **Tool visibility**, and save. The model must accept images.
2. On macOS, open **Settings > Computer use**. It names any missing permission: Accessibility, Screen Recording, or both. **Show macOS dialogs** asks macOS for them. You grant them to the app you start pbi-agent from, such as Terminal, so everything else you run there gets the same access. Windows needs no permission.
3. Start a chat with that profile and try “Open Calculator and work out 12 × 34”.

Clear **computer** in the profile to turn it off again. From the terminal:

```bash
pbi-agent config model-profiles update analysis --allowed-tools shell,read_media,sub_agent,computer
pbi-agent config computer show
```

## Two ways to work

| Mode | What happens |
| --- | --- |
| One app in the background | The agent works in that app while you go on with your own mouse and keyboard. |
| Full screen | The agent uses your real mouse and keyboard on the whole screen. A banner shows this. |

The agent prefers the background. A few commands only work while their app is in front, such as saving on macOS or typing in a browser on Windows. For those, the agent waits until you pause, brings the app forward for a moment, and then returns you to where you were. On Windows, shortcuts that a classic menu bar shows, such as Ctrl+S, run without bringing the app forward.

To allow only background work, turn off **Full-screen control** in **Settings > Computer use**. Apps are then never brought forward either.

## Stop it

- In the web chat, use the stop button.
- During full-screen control, press Esc or click **Stop** in the banner.
- For `pbi-agent run`, press Ctrl-C.

## Limits

**Settings > Computer use** applies to every profile and project. Nothing in a project’s `.agents` folder can change it, and a project command cannot turn the tool on.

**Blocked apps** are never shown to the agent or controlled by it. The defaults are pbi-agent’s own page, Privacy & Security in macOS System Settings, and common password managers. The macOS entry also covers the Bluetooth and Focus settings, which share their names with pages in that section. A blocked app is still within reach of `shell`.

The tool is only available where you can watch and stop it: the web chat and `pbi-agent run`. Kanban tasks, scheduled tasks, channels, sub-agents and the Docker sandbox never get it. Desktop actions never run at the same time, and only one session can control the desktop at once.

## Screenshots

Every call ends with a new screenshot. It goes to your model provider and appears in the timeline. pbi-agent stores it under `~/.pbi-agent/web_uploads/` and deletes it with the session, by default 30 days after the last message. When a long session is compacted, older screenshots leave the model’s context.

## Good to know

- The agent can fill in a form or click through a dialog in one go, by the names of the fields and buttons. It stops if a field does not show what it was given, for example because the app reformats phone numbers.
- On Windows, rich text editors in web pages and Electron apps, and fields in LibreOffice, only notice real typing. The agent brings the app to the front for a moment to replace their text, one line at a time, because Enter may send a message.
- The screen must be unlocked. The agent only sees windows on the current Space or virtual desktop.
- Browsers and Electron apps stop drawing when other windows cover them completely. The agent then moves such a window until a few pixels show, and moves it back when the turn ends.
- On macOS, keys go to an app’s active window. While you work in one window of an app, the agent cannot type into another window of the same app.
- Windows does not let the agent control apps that run as administrator, or answer a prompt that asks for administrator permission. You have to do that yourself.
- On Windows, some modern apps open their context menus only in full-screen mode.
- Windows support is new and less tested than macOS.
