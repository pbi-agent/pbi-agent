---
title: 'Visuals'
description: 'Every chart, table and diagram the agent can draw in an answer, with a picture and an example of each.'
---

# Visuals

A chart or a before-and-after view often says more than a paragraph. With [Interactive mode](/interactive-mode) on, the agent draws them right in its answer. Every picture here comes from the app.

<Gallery :items="[
  { shot: 'kpi', title: 'Key figures', text: 'The numbers that matter', link: '#kpi' },
  { shot: 'metric', title: 'Single values', text: 'Plain facts, side by side', link: '#metric' },
  { shot: 'progress', title: 'Progress', text: 'How far along it is', link: '#progress' },
  { shot: 'line', title: 'Line chart', text: 'Change over time', link: '#line' },
  { shot: 'bar', title: 'Bar chart', text: 'Amounts compared', link: '#bar' },
  { shot: 'donut', title: 'Donut chart', text: 'Shares of a whole', link: '#donut' },
  { shot: 'table', title: 'Table', text: 'Details to look up', link: '#table' },
  { shot: 'cards', title: 'Cards', text: 'Options next to each other', link: '#cards' },
  { shot: 'steps', title: 'Steps', text: 'A plan and where it stands', link: '#steps' },
  { shot: 'changes', title: 'Changes', text: 'What is different now', link: '#changes' },
  { shot: 'preview', title: 'Before and after', text: 'A new behavior, step by step', link: '#preview' },
  { shot: 'note', title: 'Note', text: 'The one thing not to miss', link: '#note' },
  { shot: 'mermaid', title: 'Diagram', text: 'How things connect', link: '#mermaid' },
  { shot: 'dashboard', title: 'Dashboard', text: 'Several on one card', link: '#dashboard' },
  { shot: 'tabs', title: 'Tabs and sections', text: 'More than fits at once', link: '#layout' }
]" />

## How to get one

Ask for what you want to see, or let the agent decide. Each section below starts with something you could say.

The agent then writes a `visual` block in its answer, and the chat draws it:

````markdown
December was the best month so far, mostly thanks to notebooks.

```visual
{"kind": "metric", "label": "Best day", "value": "19 December"}
```
````

You never have to write one yourself. To get the same view every time, copy an example from this page into a [skill](/customization/skills) or your [project rules](/customization/project-rules).

## Numbers

### Key figures <Badge type="info" text="kpi" /> {#kpi}

The few numbers everyone asks about first, with the change since last time.

> “Show December’s key figures next to last year’s.”

<Shot name="kpi" alt="Three key figures. Revenue €13.4K, up 21.6% in green. Refunds 2.4%, down 7.7% in green. Products 148, no change." />

```visual
{
  "columns": 3,
  "fields": [
    {"kind": "kpi", "label": "Revenue vs last December",
     "value": "€13,355", "trend": 21.6, "good_trend": "up"},
    {"kind": "kpi", "label": "Refunds vs last December", "value": "2.4%",
     "trend": -7.7, "good_trend": "down"},
    {"kind": "kpi", "label": "Products vs last month", "value": 148,
     "trend": 0}
  ]
}
```

- `trend` is the change in percent. `0` means no change. Leave it out to show the number alone.
- `good_trend` says which direction is good, `up` or `down`, and colors the change green or red. Without it, the change stays gray.
- Large numbers are shortened. Point at one to read all of it.

### Single values <Badge type="info" text="metric" /> {#metric}

Facts that need no comparison.

> “How many orders did we have, and what was the best day?”

<Shot name="metric" alt="Three plain values side by side: 680 orders, an average order of €19.64 and 19 December as the best day." />

```visual
{
  "columns": 3,
  "fields": [
    {"kind": "metric", "label": "Orders", "value": 680},
    {"kind": "metric", "label": "Average order", "value": "€19.64"},
    {"kind": "metric", "label": "Best day", "value": "19 December"}
  ]
}
```

### Progress <Badge type="info" text="progress" /> {#progress}

How far along something is, from 0 to 100 percent.

> “How far are we with the product photos?”

<Shot name="progress" alt="Two progress bars. Tests passed 96%, product photos uploaded 40%." />

```visual
{
  "columns": 2,
  "fields": [
    {"kind": "progress", "label": "Tests passed", "value": 96},
    {"kind": "progress", "label": "Product photos uploaded", "value": 40}
  ]
}
```

## Charts

Point at a chart to read exact values, or switch it to a table with the button in its corner. Put the unit in the label, not in the values. The scale fits the values, so it may not start at 0.

### Line chart <Badge type="info" text="line" /> {#line}

How something develops over time, alone or against a second line.

> “Compare the second half of this year with last year, month by month.”

<Shot name="line" alt="A line chart of revenue by month from July to December. The line for 2026 stays above the one for 2025 and climbs to 13.4K in December." />

```visual
{
  "kind": "line", "label": "Revenue by month (€)",
  "options": ["2026", "2025"],
  "rows": [
    ["Jul", 8360, 5412],
    ["Aug", 8020, 5829],
    ["Sep", 7797, 5051],
    ["Oct", 7660, 5157],
    ["Nov", 9762, 7595],
    ["Dec", 13355, 10984]
  ]
}
```

- `options` names the two lines. For a single line, leave it out and give each row one number.
- Use 2 to 30 rows, in the order they should appear.

### Bar chart <Badge type="info" text="bar" /> {#bar}

Amounts next to each other.

> “Why were orders sent back in December?”

<Shot name="bar" alt="A bar chart of refunds by reason: damaged 7, wrong item 5, too late 3, changed mind 1." />

```visual
{
  "kind": "bar", "label": "Refunds in December by reason",
  "rows": [
    ["Damaged", 7],
    ["Wrong item", 5],
    ["Too late", 3],
    ["Changed mind", 1]
  ]
}
```

With two names in `options`, every row gets a pair of bars:

> “Which categories grew since November?”

<Shot name="bars" alt="A bar chart with two bars per category, November and December. Every category grew, notebooks the most, from 167 to 236." />

```visual
{
  "kind": "bar", "label": "Orders by category",
  "options": ["November", "December"],
  "rows": [
    ["Notebooks", 167, 236],
    ["Pens", 166, 184],
    ["Paper", 132, 155],
    ["Gifts", 64, 105]
  ]
}
```

### Donut chart <Badge type="info" text="donut" /> {#donut}

Shares of a whole. The total and the percentages are worked out for you.

> “Where does December’s revenue come from?”

<Shot name="donut" alt="A donut chart with a total of 13.4K: notebooks 40.4%, gifts 29.9%, paper 18%, pens 11.7%." />

```visual
{
  "kind": "donut", "label": "December by category (€)",
  "rows": [
    ["Notebooks", 5395],
    ["Gifts", 3993],
    ["Paper", 2402],
    ["Pens", 1566]
  ]
}
```

- Use 2 to 6 parts, none of them negative.

## Lists and comparisons

### Table <Badge type="info" text="table" /> {#table}

Details you want to look up, filter or open.

> “List the files that work with prices and tell me which ones you changed.”

<Shot name="table" alt="A table with three files, what each one does and the result. The file names are links." />

```visual
{
  "kind": "table", "label": "Where prices are used",
  "headers": ["File", "What it does", "Result"],
  "rows": [
    ["src/shop/totals.py:14", "Adds up the order", "Fixed"],
    ["src/shop/catalog.py:8", "Holds the price", "Now exact"],
    ["src/shop/receipt.py:5", "Prints the receipt", "Not affected"]
  ]
}
```

- A file such as `src/shop/totals.py:14` opens in the app, at that line.
- A table with more than eight rows gets a filter.
- On a narrow screen, a table with three or more columns turns into cards. Set `presentation` to `table` or `cards` to keep one view.
- Use up to 100 rows. Every row needs one value per header.

### Cards <Badge type="info" text="cards" /> {#cards}

Two to six options next to each other, with a recommendation.

> “What are my options for a faster search?”

<Shot name="cards" alt="Two cards side by side. Add a search index is marked as recommended, the other is Remember recent searches." />

```visual
{
  "kind": "cards", "label": "Two ways to speed up search",
  "recommended": "index",
  "rows": [
    ["index", "Add a search index",
     "Instant results. Adds 3 MB to the project."],
    ["cache", "Remember recent searches",
     "Only repeated searches get faster. Nothing to add."]
  ]
}
```

- Each row holds an ID, a title and a description. `recommended` takes an ID.
- To pick one with a click, let the agent [ask with cards](/interactive-mode#cards).

### Steps <Badge type="info" text="steps" /> {#steps}

A plan, or how far a job has come.

> “Where are we with the release?”

<Shot name="steps" alt="Four steps of a release. Two are done, Publish is in progress, Tell customers is still to come." />

```visual
{
  "kind": "steps", "label": "Release 1.5",
  "items": [
    {"title": "Run the tests", "status": "done"},
    {"title": "Write the release notes", "status": "done"},
    {"title": "Publish", "status": "active",
     "detail": "Uploading the package"},
    {"title": "Tell customers", "status": "pending"}
  ]
}
```

- `status` is `done`, `active`, `pending` or `failed`. Leave out every status to get a numbered list.

### Changes <Badge type="info" text="changes" /> {#changes}

What is different now, and whether that is good news.

> “What changes for customers with the new checkout?”

<Shot name="changes" alt="Three changes to a checkout. Paying went from 4 steps to 2 steps. Guest checkout was added. Gift wrap moved and needs attention." />

```visual
{
  "kind": "changes", "label": "New checkout",
  "items": [
    {"title": "Paying", "before": "4 steps", "after": "2 steps",
     "status": "improvement", "impact": "Fewer abandoned carts"},
    {"title": "Guest checkout", "after": "Available", "status": "added"},
    {"title": "Gift wrap", "before": "On the first page",
     "after": "After payment", "status": "attention",
     "impact": "Easier to miss"}
  ]
}
```

- `status` is `improvement`, `regression`, `attention`, `unchanged`, `neutral`, `added` or `removed`. Something `added` needs only `after`, something `removed` only `before`.
- `before_label` and `after_label` rename the two sides.
- From four changes on, you can filter them by status.

### Before and after <Badge type="info" text="preview" /> {#preview}

A new behavior step by step, before anyone builds it. Play it or click through.

> “Show me how search as you type would feel compared with today.”

<Shot name="preview" alt="The first of two steps, Type c. Before, the list shows all products. After, it shows Café mug, Calendar and Card set." />

```visual
{
  "kind": "preview", "label": "Search as you type",
  "rows": [
    ["Type c", "All products", "Café mug\nCalendar\nCard set"],
    ["Type caf", "Nothing found", "Café mug"]
  ]
}
```

- Each row holds the step, the state before and the state after. Use 2 to 12 steps.
- `\n` starts a new line, up to eight per side. An empty line keeps its place.

## Text and diagrams

### Note <Badge type="info" text="note" /> {#note}

The one thing not to miss.

> “Anything I should know before I merge this?”

<Shot name="note" alt="A note titled Before you merge. It ends with a link to a line in a file." />

```visual
{
  "kind": "note", "label": "Before you merge",
  "value": "Old orders keep their totals. See src/shop/totals.py:14."
}
```

- Files in a note open in the app, as they do in a table.

### Diagram <Badge type="info" text="mermaid" /> {#mermaid}

How things connect: flows, sequences, timelines and more. Diagrams use [Mermaid](https://mermaid.js.org/intro/) in a block of its own, and work with Interactive mode off as well.

> “Draw what happens after someone places an order.”

<Shot name="mermaid" alt="A flowchart. If a new order is paid, it is packed and shipped. If not, a reminder is sent." />

```mermaid
flowchart TD
  Order[New order] --> Paid{Paid?}
  Paid -->|yes| Pack --> Ship
  Paid -->|no| Remind[Send a reminder]
```

## Several together

### Dashboard

Put up to 12 visuals in one block. A `title` places them on a card, and `columns` sets one, two or three columns.

> “Give me December on one card.”

<Shot name="dashboard" alt="A card titled December with two key figures, revenue by month as a line chart and revenue by category as a donut chart." />

```visual
{
  "title": "December",
  "description": "All numbers come from data/orders.csv.", "columns": 2,
  "fields": [
    {"kind": "kpi", "label": "Revenue vs last December",
     "value": "€13,355", "trend": 21.6, "good_trend": "up"},
    {"kind": "kpi", "label": "Orders vs last December", "value": 680,
     "trend": 23.9, "good_trend": "up"},
    {
      "kind": "line", "label": "Revenue by month (€)",
      "rows": [
        ["Sep", 7797],
        ["Oct", 7660],
        ["Nov", 9762],
        ["Dec", 13355]
      ]
    },
    {
      "kind": "donut", "label": "By category (€)",
      "rows": [
        ["Notebooks", 5395],
        ["Gifts", 3993],
        ["Paper", 2402],
        ["Pens", 1566]
      ]
    }
  ]
}
```

- Without `columns`, small figures share a row and everything else gets the full width.
- On a narrow screen everything stacks.

### Tabs and sections {#layout}

Give every visual a `group`, and choose with `layout` how the groups appear.

> “Show the release with its tests and notes in separate tabs.”

<Shot name="tabs" alt="A card titled Release 1.5 with two tabs, Tests and Notes. Tests is open and shows 96% passed and a total of 214." />

```visual
{
  "title": "Release 1.5", "layout": "tabs", "columns": 2,
  "fields": [
    {"kind": "progress", "group": "Tests", "label": "Passed", "value": 96},
    {"kind": "metric", "group": "Tests", "label": "Total", "value": 214},
    {"kind": "note", "group": "Notes", "label": "Known issue",
     "value": "Search is slow on the first visit."},
    {"kind": "note", "group": "Notes", "label": "Next",
     "value": "Add a search index."}
  ]
}
```

| `layout` | What you get |
| --- | --- |
| `sections` | All groups below each other, each with a heading. This is the default. |
| `tabs` | One group at a time. Needs at least two groups. |
| `accordion` | Groups that open and close. |

## Limits

A block holds up to 12 visuals in up to six groups, and up to 32 KiB. A label or a table cell has up to 200 characters, a note up to 4,000. If something in a block is not valid, the chat shows its source instead of a picture.
