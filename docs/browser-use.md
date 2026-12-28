---
title: 'Browser Control'
description: 'Let the agent work in your running Chrome, and record what it did.'
---

# Browser Control

The `browser_use` tool lets the agent work in the Chrome you already have open, including sites you are signed in to. It can manage tabs, read pages, click, type, take screenshots, run JavaScript and send raw Chrome DevTools Protocol (CDP) commands. Nothing extra to install.

::: warning
With this tool the agent can do anything you can do in that browser, in every signed-in account. Turn it on only in the model profiles that need it, and watch work that matters.
:::

## Set up

1. In Chrome 144 or later, open `chrome://inspect/#remote-debugging` and turn on **Allow remote debugging for this browser instance**. You do this once.
2. Turn on `browser_use` under **Settings → Model Profiles → Tool visibility**, or by name:

   ```bash
   pbi-agent config model-profiles update analysis --allowed-tools shell,read_media,sub_agent,browser_use
   ```

3. Ask for something in the browser, for example “Open our staging site and check that sign-up works.” pbi-agent asks before the first use in each chat. Allow or block access for the whole session, including sub-agents. Chrome separately asks whether to allow the connection. Click **Allow**.

For one-shot runs, give advance consent with `--allow-browser-use`. For scheduled or Kanban tasks, opt in when creating or editing the task. This is off by default, including for existing tasks. A saved refusal cannot be overridden.

Chrome asks again for each new connection. `pbi-agent web` keeps one connection for all chats and closes it after 30 minutes without use. Each `pbi-agent run` is its own connection. While connected, Chrome shows a banner in its windows.

Brave has the same setting, and other Chromium browsers that offer it should work too. Browsers without it need [an address](#connect-to-another-browser).

## How the agent works

The agent opens its own background tab, so your visible tab stays put. Each chat and sub-agent has its own current tab. To work in a tab you already have open, name it: “In my Jira tab, …”. The tab list covers the Chrome profile you used last. Incognito windows and other profiles are left out.

It reads pages as an outline of roles, names and states, with a number for each control:

```text
main:
  # Sign in
  [3] textbox: Email = a@b.co (required)
  [4] textbox: Password
  [5] checkbox: Remember me (checked)
  [6] button: Sign in
```

It then acts on those numbers. They stop working when the page changes, so an old number never clicks something new. Cross-site frames and shadow DOM are included. CSS selectors and screenshot coordinates cover the rest.

Screenshots stay part of the conversation, so you can ask about them in later messages. They are stored in `~/.pbi-agent/web_uploads/` and removed with old sessions, after 30 days by default. If you switch to another model, the agent takes a new one instead.

Several calls in one turn run in order. If one fails, the rest are skipped, so a half-filled form is not submitted.

| Action | Purpose |
| --- | --- |
| `tabs`, `open`, `close`, `show` | List tabs, open a background tab, close one, or bring one to the front. |
| `goto` | Load a URL, or go `back`, `forward` or `reload`. |
| `snapshot` | Read the outline. `query` returns only matching elements, `ref` one part of the page. |
| `screenshot` | Look at the viewport, one element, or the `full` page. `path` also saves a PNG, JPEG or WebP. |
| `click`, `hover`, `scroll`, `press` | Use the mouse and keyboard. Shortcuts look like `Mod+A`. |
| `drag` | Drag an element or point to another one: cards, list items, sliders. Your own mouse is not used. |
| `type` | Replace the content of a field, choose a drop-down option, or set a date. |
| `upload` | Put workspace files into a file input. |
| `wait` | Wait for text or a selector to appear, or to go away. |
| `dialog` | Answer an alert, confirmation, prompt or “leave page” question. |
| `js` | Run JavaScript in the page. `path` saves a large result to a file. |
| `cdp` | Send a raw DevTools command. `path` saves files such as PDFs. |
| `events` | Read console messages, errors and failed requests since the last read, or raw events by name. `Fetch`, `Debugger` and `WebAuthn` events need their domain turned on with `cdp` first, because that can freeze the page or change how it works. |
| `record` | Start, stop, list and export recordings. |

For `screenshot` and CDP `Page.captureScreenshot`, `path` supplies the filename. Each capture gets a unique directory under `~/.pbi-agent/browser-screenshots/`, and the result shows the saved path. For example, `out/before.png` saves `before.png` there, not in the workspace.

Other `path` options and `upload` only accept files inside the workspace. The agent is told to treat page content as data, to ask before sending, buying, deleting or sharing, and to leave passwords, codes and CAPTCHAs to you. These are instructions to the model, not enforced limits, and `js` and `cdp` can reach anything the browser can.

## Recordings

Ask for one before the work starts: “Record yourself creating an invoice.” In web chat, the finished recording appears as a card:

- **Replay** opens a page that plays each step with the pointer, clicks and page changes.
- Ask to “export it as a video” for a 1080p MP4 that plays in the chat. **Save video** on the replay page does the same. Your browser encodes the video, so no other software is needed.

Recordings stay on your computer, in `~/.pbi-agent/browser-recordings/`, readable only by you. Nothing deletes them automatically; remove a folder to delete one.

| File | Content |
| --- | --- |
| `recording.html` | The replay page with every frame inside. Open or share this one file. |
| `steps.jsonl` | One line per action: label, page, pointer position, frames and any error. |
| `frames/` | JPEG screenshots before and after actions that changed the page. |
| `video.mp4` | The exported video. |

Frames show what was on screen. Check them before sharing. Typed text and URL queries are left out of the trace, and password fields show dots as usual. A recording holds up to 500 steps and covers one agent: work done by its sub-agents is not included.

## Connect to another browser

By default pbi-agent looks for a browser on port 9222 that asks for approval, then for the port each running browser wrote to its profile folder. If `chrome://inspect/#remote-debugging` shows another port, or you want a separate browser without your accounts, set the address:

```bash
PBI_AGENT_BROWSER_CDP_URL=http://127.0.0.1:9333
```

To start a separate browser on macOS:

```bash
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --remote-debugging-port=9333 --user-data-dir=/tmp/agent-chrome
```

Such a browser does not ask for approval: any program on your computer can control it while it runs.

## Troubleshooting

| Problem | What to do |
| --- | --- |
| “No browser with remote debugging on was found” | Start Chrome and repeat step 1. macOS can also block access to Chrome’s profile folder; set the address as above. |
| “Chrome is asking the user to allow remote debugging” | Click **Allow** in Chrome. The request stays open, so the agent only has to try again. |
| “The tab does not answer” | Chrome may have put the tab to sleep. Ask the agent to reload it, or click it yourself. |
| Nothing is found in the [Docker sandbox](/sandbox) | The sandbox has no access to the browser on your computer. Run pbi-agent directly. |
