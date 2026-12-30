---
title: 'Model Profiles'
description: 'Saved model profiles, runtime resolution, profile selection, and profile fields.'
---

# Model Profiles

A model profile is a saved runtime preset tied to one saved provider. Providers answer “how do I connect?”; model profiles answer “what model and runtime settings should this run use?”

## Providers vs profiles

| Entity | Stores | Examples |
| --- | --- | --- |
| Provider | Connection settings | provider kind, API key, ChatGPT or GitHub Copilot account auth, Azure endpoint, generic API URL, Google Cloud project/location |
| Model Profile | Runtime settings | model, sub-agent model, reasoning effort, reasoning summary, max tokens, tool visibility, retries, compaction threshold |

This separation lets you create multiple profiles for the same provider, such as `fast`, `analysis`, `review`, or `azure-prod`.

## Create a profile in the web UI

1. Open **Settings**.
2. Add at least one provider.
3. In **Model Profiles**, choose **Add Profile**.
4. Select the provider.
5. Choose or enter the model.
6. Optionally choose a reasoning effort, or open **Advanced** for reasoning summary, token limits, tool visibility, retries and compaction.
7. Save the profile.
8. Select it as **Active default** if you want new sessions and runs to use it automatically.

The profile selector in the Sessions page can override the active default for the current live session.

## Create a profile from the CLI

```bash
pbi-agent config providers create \
  --name "OpenAI Main" \
  --kind openai \
  --api-key "$OPENAI_API_KEY"

pbi-agent config model-profiles create \
  --name analysis \
  --provider-id openai-main \
  --model gpt-5.4 \
  --sub-agent-model gpt-5.4-mini \
  --reasoning-effort xhigh \
  --reasoning-summary detailed \
  --allowed-tools shell,read_media,web_search \
  --max-tool-workers 4

pbi-agent config model-profiles select analysis
```

## Runtime resolution order

When a runtime command starts, pbi-agent resolves settings in two phases:

1. Select a base model profile from `--profile-id`, then `PBI_AGENT_PROFILE_ID`, then the saved active default profile.
2. Compile that profile with its provider, then overlay explicit CLI flags and environment variables.

If no profile is selected, pbi-agent falls back to CLI flags, environment variables, and provider defaults.

## Profile fields

| Field | Purpose |
| --- | --- |
| Name | Human-readable label shown in Settings, Sessions, and board configuration. |
| ID | Stable identifier used by CLI flags and saved records. If omitted on create, it is generated from the name. The web form always generates it; use the CLI to set your own. |
| Provider | Saved provider this profile uses for connection/auth settings. |
| Model | Main model for normal turns. Empty means provider default. |
| Sub-agent model | Model used by the `sub_agent` tool. Empty falls back to the profile's main model/default behavior. Set it with the CLI; the web form keeps a saved value unless you change the provider. |
| Reasoning effort | Optional provider-level reasoning setting: `low`, `medium`, `high`, or `xhigh`. |
| Reasoning summary | OpenAI, ChatGPT and Azure OpenAI Responses support `auto`, `concise`, `detailed` and `none`. Auto lets the model choose the detail level. None disables summaries. Gemini Interactions accepts `auto` or `none`. Anthropic adaptive thinking supports `auto`, `summarized` and `omitted`. This setting leaves reasoning effort unchanged. |
| Max tokens | Provider output-token cap. Empty means the project default. |
| Service tier | OpenAI-only service tier such as `auto`, `default`, `flex`, or `priority`. |
| Tool visibility | Select built-in tools by exact name. |
| Max tool workers | Maximum number of local tool calls that can execute in parallel. |
| Max retries | Retry count for transient provider failures. |
| Compact threshold | Context-token threshold for automatic compaction where supported. |

## Reasoning summaries

In **Advanced → Reasoning summary**, choosing **Auto** clears the saved preference.
For [Gemini Interactions](https://aistudio.google.com/docs/thinking#summaries) (`google`), **Auto** requests thought summaries (`generation_config.thinking_summaries: "auto"`). Gemini may return only a signature. **None** sends `"none"` without disabling thinking or changing token charges. This setting does not apply to Google Cloud (`google_gcp`).

For [Anthropic adaptive thinking](https://platform.claude.com/docs/en/build-with-claude/thinking), **Auto** leaves `thinking.display` unset. Most recent Claude models hide summaries by default. Choose **Summarized** to request a summary when Claude thinks, or **Omitted** to hide it without disabling thinking or reducing token charges.

For a single run, use `--reasoning-summary` before `run` or set `PBI_AGENT_REASONING_SUMMARY`.

```bash
pbi-agent --profile-id analysis --reasoning-summary concise run -p "Review the changes"
pbi-agent config model-profiles update analysis --clear-reasoning-summary
```

If you temporarily override the Azure endpoint with Chat Completions or Anthropic Messages, the run ignores the saved summary preference. Explicit summary flags and environment overrides require a supported endpoint.

## Profile tool visibility

Profiles can limit which built-in tool names are exposed to model turns that
use that profile. In the web UI, edit a profile, open **Advanced** and set **Tool visibility**. In
the CLI, use `--allowed-tools` when creating or updating a profile:

```bash
pbi-agent config model-profiles update analysis --allowed-tools shell,read_media,web_search
pbi-agent config model-profiles update images --allowed-tools read_media
```

Profiles default to `shell`, `read_media`, and `sub_agent`. Select individual tools by name, including optional `web_search`, `read_web_url`, [`browser_use`](/browser-use) and [`computer`](/computer-use). An explicit list replaces the defaults; an empty list disables all configurable tools. Only Interactive mode in chat controls `interact`. `shell` permits reading and writing files. Removing it does not add alternative file tools.

Run flags and project command or agent frontmatter replace this selection for the relevant turn or run. MCP tools are independent. See [Built-in tools](/tools#availability-controls).

## Model discovery

For providers that support model discovery, the profile form shows a model dropdown. When models cannot be listed, enter the model ID as text. To use a model ID that is not listed yet, set it with `pbi-agent config model-profiles update <id> --model <model>`; the form keeps it and marks it as custom.

Azure uses deployment names as model values, so enter your Azure deployment name manually.

## Active default profile

The active default profile is used by:

- New web sessions when no explicit profile is selected.
- `pbi-agent run` when no `--profile-id` or environment override is provided.
- Kanban task runs when neither the task nor its stage specifies a profile.
- Scheduled tasks without a profile of their own, at the time of each run.

You can clear the active default in Settings by choosing **No default**.

## Profile overrides by workflow

| Workflow | Override location |
| --- | --- |
| One CLI run | `--profile-id PROFILE_ID` |
| Environment default | `PBI_AGENT_PROFILE_ID=PROFILE_ID` |
| Web session | Profile menu under the prompt box |
| Project slash command | `model_profile_id` in the `.agents/commands/*.md` command frontmatter |
| Project sub-agent | `model_profile_id` in the `.agents/agents/*.md` agent frontmatter |
| Kanban stage | Stage profile in the board editor |
| Kanban task | Task profile override in the task modal |
| Scheduled task | Model profile in the form of the task, or `--profile-id` of `pbi-agent schedules` |

A project slash command profile override applies only to that command submission. It bypasses the profile selected in the web session for the submitted turn, but does not change the active default profile or that selection for later non-command turns.

A project sub-agent profile override applies only to that delegated child run. The parent session keeps its selected profile for the active turn and for later turns.

## Related pages

- [Providers](/providers)
- [Web UI](/web-ui)
- [Kanban Dashboard](/kanban-dashboard)
- [Environment Variables](/environment)
