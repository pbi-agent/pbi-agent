---
title: 'Interactive Mode'
description: 'Answer with a click and see the result: forms, pick lists and reports right in the chat.'
---

# Interactive Mode

Some questions are quicker to click than to type. With Interactive mode, the agent asks with a real form and answers with charts and reports, right in the conversation.

<Shot name="card-form" alt="A form titled Monthly sales report. It asks where the report should go, what it should show and when it should run, with suggested answers already selected." />

**Continue** sends your answers, and the agent goes on with them. **Cancel** sends nothing, and the agent goes on without.

## Turn it on or off

Interactive mode is on by default in the [web chat](/web-ui). Change it in **Settings → Preferences → Interactive mode**, or press `Shift+Tab` in the chat. Your browser remembers the choice, and it counts from your next message.

It is made for conversations. `pbi-agent run`, [board tasks](/kanban-dashboard), [scheduled tasks](/scheduled-tasks) and sub-agents work on their own, so they never stop to ask.

## Just ask

You don’t need to know any of the names on this page. Say how you would like to answer:

| You want to | Say |
| --- | --- |
| Settle things before the work starts | “Ask me what you need in a form before you begin.” |
| Choose between ideas | “Show me three options as cards and let me pick one.” |
| Decide item by item | “List the outdated packages and let me tick the ones to update.” |
| See where things stand | “Show me the test results as a report.” |

## Ways to ask

The agent picks what fits and can combine up to 12 of them in one form.

<Gallery :items="[
  { shot: 'ask-single', title: 'One of several', text: 'With a word on each', link: '#single' },
  { shot: 'ask-multi', title: 'Any number', text: 'Tick what applies', link: '#multi' },
  { shot: 'ask-pick', title: 'Cards', text: 'Compare, then pick', link: '#cards' },
  { shot: 'ask-rows', title: 'Rows of a table', text: 'Decide item by item', link: '#table' },
  { shot: 'ask-small', title: 'Text, numbers and switches', text: 'For everything else', link: '#text' },
  { shot: 'card-quick', title: 'Quick questions', text: 'Answer with one key', link: '#quick' }
]" />

The JSON below each picture is what the agent sends to its `interact` tool. Copy one into a [skill](/customization/skills) or your [project rules](/customization/project-rules) to be asked the same way every time.

### One of several <Badge type="info" text="single" /> {#single}

One answer, with a short explanation of each and a recommendation.

<Shot name="ask-single" alt="What kind of release is this? Three options with a short explanation each. Minor is recommended and selected." />

```json
{
  "title": "Release",
  "fields": [
    {
      "id": "part", "kind": "single",
      "label": "What kind of release is this?",
      "options": ["Patch", "Minor", "Major"],
      "descriptions": [
        "Only fixes", "New features, nothing breaks",
        "Something changes for existing users"
      ],
      "recommended": "Minor", "default": "Minor"
    }
  ]
}
```

- `descriptions` needs one entry per option, in the same order.
- `recommended` only adds the badge. `default` selects an answer in advance.

Without descriptions or a recommendation, it becomes a compact menu:

<Shot name="ask-select" alt="A closed menu labeled Time zone with Paris selected." />

```json
{
  "title": "Time zone",
  "fields": [
    {"id": "zone", "kind": "single", "label": "Time zone",
     "options": ["Paris", "London", "New York", "Tokyo"],
     "default": "Paris"}
  ]
}
```

### Any number <Badge type="info" text="multi" /> {#multi}

Several answers at once. `descriptions` work here too.

<Shot name="ask-multi" alt="What may I remove? Three checkboxes with details. Unused images and empty folders are ticked, old exports is not." />

```json
{
  "title": "Clean-up",
  "fields": [
    {
      "id": "remove", "kind": "multi", "label": "What may I remove?",
      "options": ["Unused images", "Old exports", "Empty folders"],
      "descriptions": [
        "12 files, 48 MB", "Everything older than a year", "3 folders"
      ],
      "default": ["Unused images", "Empty folders"]
    }
  ]
}
```

### Cards <Badge type="info" text="cards" /> {#cards}

Two to six options that need a comparison. The agent gets the ID of the card you pick.

<Shot name="ask-pick" alt="Where should orders live? Two cards, SQLite and PostgreSQL. SQLite is recommended and selected." />

```json
{
  "title": "Storage",
  "fields": [
    {
      "id": "database", "kind": "cards",
      "label": "Where should orders live?", "selectable": true,
      "recommended": "sqlite", "default": "sqlite",
      "rows": [
        ["sqlite", "SQLite", "One file, no server to run"],
        ["postgres", "PostgreSQL", "For several people writing at once"]
      ]
    }
  ]
}
```

- Each row holds an ID, a title and a description.
- Without `selectable`, the cards are [only shown](/visuals#cards).

### Rows of a table <Badge type="info" text="table" /> {#table}

A list to go through item by item. You can filter it, and rows you ticked stay ticked while hidden.

<Shot name="ask-rows" alt="Which updates should I install? A table of three packages, each with its update and risk. Two of the three rows are ticked." />

```json
{
  "title": "Updates",
  "fields": [
    {
      "id": "packages", "kind": "table",
      "label": "Which updates should I install?", "selectable": true,
      "headers": ["Package", "Update", "Risk"],
      "rows": [
        ["requests", "2.31 → 2.33", "Low"],
        ["pillow", "10.2 → 12.0", "Medium"],
        ["django", "4.2 → 6.0", "High"]
      ],
      "default": ["requests", "pillow"]
    }
  ]
}
```

- The first column is the ID of the row, so every value in it must be different.
- `default` ticks rows in advance.

### Text, numbers and switches <Badge type="info" text="text" /> <Badge type="info" text="number" /> <Badge type="info" text="textarea" /> <Badge type="info" text="toggle" /> {#text}

Everything that is not a choice between options.

<Shot name="ask-small" alt="A form in two columns: a name, a number for low stock, a longer text about what the shop sells and a switch that is off." />

```json
{
  "title": "New shop", "columns": 2,
  "fields": [
    {"id": "name", "kind": "text", "label": "Name",
     "default": "Paper & Pens"},
    {"id": "stock", "kind": "number",
     "label": "Warn me when stock falls below", "default": 10},
    {"id": "about", "kind": "textarea", "label": "What does it sell?",
     "default": "Notebooks, pens and gifts."},
    {"id": "public", "kind": "toggle",
     "label": "Open it to customers right away", "default": false}
  ]
}
```

### Quick questions {#quick}

Up to three short questions, one at a time. Press `1`, `2` or `3` to choose, or type your own answer.

<Shot name="card-quick" alt="The first of two questions, How should the emails sound? Three suggestions numbered 1 to 3, with Friendly recommended, and a field for your own answer." />

```json
{
  "title": "Two quick questions",
  "fields": [
    {"id": "tone", "kind": "text",
     "label": "How should the emails sound?",
     "options": ["Friendly", "Formal", "Playful"]},
    {"id": "language", "kind": "text", "label": "Which language first?",
     "options": ["English", "French", "German"]}
  ]
}
```

- You get this view when every question is a required `text` field with exactly three suggestions in `options`, and the form has no description, columns, groups or defaults.
- The first suggestion is marked as recommended.

## Reports

A report is a card in the conversation that needs no answer, so the agent keeps working. It can hold everything on the [Visuals](/visuals) page except diagrams.

<Shot name="report" alt="A report titled Test results. 197 tests passed and 3 failed. A table lists what failed, and a note names the likely cause." />

```json
{
  "mode": "display", "title": "Test results",
  "fields": [
    {"kind": "metric", "label": "Passed", "value": 197},
    {"kind": "metric", "label": "Failed", "value": 3},
    {
      "kind": "table", "label": "What failed",
      "headers": ["Test", "Problem"],
      "rows": [
        ["tests/test_search.py:42", "Finds nothing for “café”"],
        ["tests/test_export.py:17", "Writes an empty file"],
        ["tests/test_labels.py:8", "Prints “?” instead of “é”"]
      ]
    },
    {"kind": "note", "label": "Likely cause",
     "value": "All three started with yesterday’s change to src/shop/text.py:23."}
  ]
}
```

- `mode` is what makes it a report. Without it, the agent waits for an answer.
- A form can show visuals too, next to its questions.

## What the agent gets back

Your answers, under the IDs of the fields. The form at the top of this page returns:

```json
{
  "status": "submitted",
  "values": {
    "send": "file", "numbers": ["Revenue", "Orders", "Best sellers"],
    "day": "First day of the month", "compare": true
  }
}
```

::: details The JSON of that form
```json
{
  "title": "Monthly sales report",
  "description": "I have the numbers. Four things are up to you.",
  "fields": [
    {
      "id": "send", "kind": "cards", "label": "Where should it go?",
      "selectable": true, "recommended": "file", "default": "file",
      "rows": [
        ["file", "A file in the project",
         "Saved in reports/, ready to commit"],
        ["chat", "This chat", "Shown here, nothing is saved"]
      ]
    },
    {"id": "numbers", "kind": "multi", "label": "What should it show?",
     "options": ["Revenue", "Orders", "Refunds", "Best sellers"],
     "default": ["Revenue", "Orders", "Best sellers"]},
    {"id": "day", "kind": "single", "label": "When should it run?",
     "options": ["First day of the month", "Last day of the month"],
     "recommended": "First day of the month",
     "default": "First day of the month"},
    {"id": "compare", "kind": "toggle",
     "label": "Compare with the year before", "default": true}
  ]
}
```
:::

**Cancel** gives it `{"status": "cancelled"}` and none of your answers.

If you reload the page, a waiting form comes back, but not what you had filled in. Your answers go to the model, so never enter passwords or other secrets.

## Limits

- A form or report has a `title`, 1 to 12 fields and up to 32 KiB.
- Every question needs an answer. With `"required": false` it becomes optional.
- An `id` starts with a letter, followed by letters, digits or `_`. Each one can appear only once.
- `columns`, `group` and `layout` arrange a form the way they arrange [visuals](/visuals#layout). Nothing you filled in is lost when you switch tabs.
