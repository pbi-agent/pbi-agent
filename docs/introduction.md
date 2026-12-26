---
title: 'Introduction'
description: 'What pbi-agent is, how it is structured, and which providers it supports.'
---

# What Is pbi-agent?

`pbi-agent` is a local coding agent for multi-domain workspace automation. It communicates with providers over synchronous HTTP REST APIs using `urllib.request`, so the runtime does not depend on provider SDKs.

::: tip
The same CLI surface can target OpenAI, xAI, Google Gemini, Google Cloud Vertex AI, Anthropic, or a generic OpenAI-compatible backend.
:::

## Architecture Overview

The runtime is intentionally small and linear:

```text
CLI
  -> config resolution (.env, env vars, flags)
  -> workspace MCP discovery (.agents/mcp.json)
  -> provider backend
  -> agent session
  -> tool runtime (parallel ThreadPoolExecutor)
  -> built-in tools + MCP tools
```

| Layer | Responsibility |
| --- | --- |
| CLI | Parses global options, inserts the default `web` command when needed, and dispatches subcommands. |
| Config | Resolves provider, API key, model, retry limits, and other runtime settings. |
| Provider | Sends synchronous HTTP requests to the selected API shape and normalizes tool calls and text output. |
| Agent Session | Runs interactive sessions, single-turn execution, and delegated `sub_agent` child sessions. |
| Tool Runtime | Executes requested tools serially or in parallel based on `--max-tool-workers`. |
| Tool Catalog | Merges built-in tools with any discovered MCP tools and project sub-agent choices before provider setup. |
| Tools | Exposes `shell` for commands and file edits, `read_media` for images, and `sub_agent` for delegation, plus optional web, interactive, and MCP tools. |

## Supported Providers

| Provider | API Shape | Default Endpoint | Default Model | Default Sub-Model |
| --- | --- | --- | --- | --- |
| OpenAI | Responses API | `https://api.openai.com/v1/responses` | `gpt-5.4` | `gpt-5.4-mini` |
| Azure | Responses API, Chat Completions API, or Anthropic Messages API by endpoint | required `--responses-url` | `gpt-4.1` | `gpt-4.1-mini` |
| xAI | Responses API | `https://api.x.ai/v1/responses` | `grok-4.20` | `grok-4-1-fast` |
| Google | Interactions API | `https://generativelanguage.googleapis.com/v1beta/interactions` | `gemini-3.1-pro-preview` | `gemini-3-flash-preview` |
| Google Cloud Vertex AI | Gemini `generateContent`, OpenAI-compatible, or Anthropic-compatible Vertex APIs by model | derived from project/location or `--responses-url` | `gemini-2.5-flash` | `gemini-2.5-flash` |
| Anthropic | Messages API | `https://api.anthropic.com/v1/messages` | `claude-opus-4-6` | `claude-sonnet-4-6` |
| Generic | Chat Completions API | `https://openrouter.ai/api/v1/chat/completions` | none; the `model` field is omitted when unset | none |

::: details Conversation history mode
OpenAI, xAI, and Google keep conversation state server-side by passing a previous response or interaction ID. Google Cloud Vertex AI, Anthropic, and Generic keep history client-side by re-sending accumulated messages on each turn.
:::

## Read Next

- [Installation](/installation)
- [Providers](/providers)
- [Web UI](/web-ui)
- [Session Commands](/session-commands)
- [Kanban Dashboard](/kanban-dashboard)
- [Scheduled Tasks](/scheduled-tasks)
- [Model Profiles](/model-profiles)
