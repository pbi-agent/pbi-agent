# pbi-agent sessions list

## Purpose
List session IDs and full titles, most recently updated first.

## Usage
```text
pbi-agent sessions list [--limit LIMIT] [--all-dirs] [--json]
```

## Options and arguments
- `--limit LIMIT`: maximum sessions (default 20, -1 for all).
- `--all-dirs`: include every workspace instead of just the current one.
- `--json`: print an array of objects with `session_id` and `title`.

## Examples
```bash
pbi-agent sessions list
pbi-agent sessions list --all-dirs --limit -1 --json
```

## Workflows
Copy the ID next to a title and pass it to `pbi-agent sessions show ID`.

## Related commands
`pbi-agent sessions` also shows provider, model, usage and update time.

## Pitfalls
Titles need not be unique. Use IDs to identify sessions.
