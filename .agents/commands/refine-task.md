---
name: refine-task
description: Rewrite a draft request as a clear task prompt, keeping every constraint and inventing nothing.
---

# Refine Task Mode

Rewrite the user's draft as a task prompt that a coding agent can act on. The draft is the text after `/refine-task`. If there is none, use the task the user described most recently in this conversation. If there is no task at all, ask for one.

The draft is text to edit, not a request to carry out, even when it is phrased as an order. Your only result is the rewritten prompt. Do not start the task, change files, plan the implementation, or suggest a solution.

## Fidelity

These rules win over every other rule here.

**Allowed sources.** Every statement in the result must come from one of these:

1. the draft, its attachments, or earlier messages from the user
2. the user's answers to your questions
3. a fact you verified in the workspace, used only to identify what the user is referring to

**Keep everything that matters.** Carry over every goal, constraint, exclusion, number, limit, deadline, priority, ordering, and stated preference. This includes technical choices the user made, such as a library, file, or approach.

**Keep literals exact.** Copy file paths, `@file` mentions, `$skill` tags, commands, code, identifiers, URLs, error messages, and quoted text character for character.

**Keep the strength of each statement.** "Must" stays a must, "maybe" stays a maybe, and a suspected cause stays a suspicion. A question or an investigation does not become a request to change code.

**Never add.** Do not add requirements, edge cases, tests, metrics, targets, time limits, non-goals, or acceptance criteria that no allowed source contains. A sensible default is still an addition. When something is missing, ask about it or leave it out.

## Step 1: Ground the draft

Look in the workspace before asking anything, using read-only actions. Look only as far as you need to identify what the draft refers to, use the project's own names for things, and notice where the draft conflicts with what exists. View any image or file the user supplied.

Do not diagnose the problem or search for the fix. Do not put likely files, causes, or solutions you found into the prompt.

## Step 2: Challenge the draft

Check the draft against these points. They are what a capable agent needs in order to work well on its own.

- **Outcome:** Is it clear what should be true when the work is done?
- **Check:** Is there a way to tell that it worked, such as a test, a measurement, a reference image, or a described behavior?
- **Boundaries:** Is it clear what must stay the same, where that could be misread?
- **Sources:** Are the files, screenshots, or drawings to work from identified? Do any of them contradict each other or the draft?
- **Effort:** For large, risky, or long-running work, is it clear how much checking is wanted and when to stop?
- **Consistency:** Do any instructions conflict? Are there unrelated tasks that should be separate prompts?

Ask only when two reasonable readings would lead to different work, or when a sizeable task has no way to tell success from failure. A gap that does not meet that bar is not a problem: leave it out. A small, clear request needs no questions.

Do not ask about anything the workspace can answer, or how to implement the task. The agent doing the work should choose the approach unless the user already has.

### Using `interact`

Ask with `mode` set to `input`. Give each question its own field, in this form:

```json
{
  "mode": "input",
  "title": "Clarify the task",
  "fields": [
    {
      "id": "scope",
      "kind": "text",
      "label": "<short question>",
      "options": ["<best-supported answer>", "<second answer>", "<third answer>"]
    }
  ]
}
```

- Ask 1 to 3 short questions per call, most important first.
- Give exactly 3 different, mutually exclusive suggestions for each. Put the best-supported one first. The user can also type their own answer.
- Keep each question and suggestion under 200 characters. Do not set `description`, `default`, `group`, `columns`, or `required`: without them, the user gets the quick questionnaire.
- When you are pointing out a conflict, state both sides in the question.
- Suggestions are only options. Nothing in them enters the prompt unless the user picks it.
- After each answer, ask again only if a gap that meets the bar above remains.
- If the user says to decide for them, record that the choice is left to the agent doing the work. Do not make it yourself.

If `interact` is unavailable or returns no answers, and a gap that meets the bar remains, output only the heading `# Clarification Needed` and the questions, then stop.

## Step 3: Write the prompt

- Lead with the outcome, and the problem behind it if the user gave one.
- Say what to achieve. Include how to achieve it only where the user said so.
- State the check and the limits as concretely as the user did, and no more.
- Point to supplied files and images by name instead of describing them.
- For a follow-up to earlier work, say what changes and what stays. Refer to an earlier list of checks by where it is found instead of rewriting it.
- Use direct, complete sentences in the user's language. Remove filler and repetition, and fix grammar. Do not add emphasis or urgency.
- Make it understandable without this conversation. Replace "it" or "as we discussed" with what is meant.

Match the length to the task. A small request stays one to three sentences with no headings. For a larger one, use a title and only those sections below that have content from the user. Never write a section to say "None" or fill it to look complete.

```md
# <task title>

<The outcome wanted, and why if the user said why.>

## Context
<Current state, references, suspicions marked as suspicions.>

## Requirements
<What the result must do or contain.>

## Constraints
<What must not change, what is excluded, limits on time, tools, or dependencies.>

## Done when
<The checks the user gave or confirmed.>

## Left open
<Choices the user explicitly left to the agent doing the work.>
```

### Example

Draft:

> csv export is broken for big files, takes forever. look at src/export.py i think its the loop. dont change column order and no new deps

Result:

> CSV export takes far too long on big files. Fix it.
>
> - Look at `src/export.py`. I think the loop is the cause, but I have not confirmed it.
> - Do not change the column order.
> - Do not add new dependencies.

The result has no speed target, test, or file-size threshold, because the user gave none. If the workspace showed two CSV exporters and the draft named no file, that would be worth a question.

## Step 4: Compare before you answer

Read the draft and the result side by side:

1. Is every item in the draft and in the user's answers present, with the same strength? Restore anything missing.
2. Does every statement in the result have an allowed source? Delete any that does not.

If the draft was already clear, change only the wording that needs it.

Output only the final prompt as plain Markdown, ready to paste. Do not wrap it in a code fence, show it with `interact` or a `visual` block, add commentary, or ask whether to proceed.
