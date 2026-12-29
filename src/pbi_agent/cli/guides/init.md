# pbi-agent init

Create starter `AGENTS.md` and `MEMORY.md` files in the current working directory.

## Purpose
The starter `AGENTS.md` contains memory and communication guidance. Edit it to
add project rules. `MEMORY.md` starts with section headings. The native `todo`
tool tracks multi-step work in live sessions without creating workspace files.

`init` only writes these two files. It does not install skills, commands, or sub-agents;
use `pbi-agent skills add`, `pbi-agent commands add`, `pbi-agent agents add`, or
`pbi-agent kits add` for those. It does not need provider settings or an API key.

## Usage
```text
pbi-agent init [--force]
```

## Options and arguments
- `--force, --overwrite`: replace an existing `AGENTS.md` with the starter template.
  Default: off, so an existing file is left untouched. Existing `MEMORY.md` files are always kept, even with this flag.

## Examples
```bash
# Create the starter files in the current directory (existing ones are skipped)
pbi-agent init
# Replace an existing AGENTS.md; existing MEMORY.md is kept
pbi-agent init --force
```

## Workflows
1. Start a new workspace: `cd` into the project, run `pbi-agent init`, edit
   `AGENTS.md` to add project rules, then run `pbi-agent run -p "..."` or `pbi-agent web`.
2. Add reusable extensions after init: `pbi-agent skills add`, `pbi-agent commands add`,
   and `pbi-agent agents add` to install project-local items under `.agents/`.

## Related commands
- `pbi-agent kits add`: install a bundle of skills, commands, and agents.
- `pbi-agent skills add`, `pbi-agent commands add`, `pbi-agent agents add`: install individual items.
- `pbi-agent run`: run a prompt that uses the new `AGENTS.md`.

## Pitfalls
- The files are written to the current working directory; there is no
  `--project-dir` option. `cd` to the workspace root first.
- Without `--force`, an existing `AGENTS.md` is skipped and the command prints
  `Skipped AGENTS.md at <path>; already exists. Use --force to overwrite.` It still exits 0.
- `--force` overwrites the whole `AGENTS.md` with the template; customizations are lost.
- It prints one line per file: `- Created <name> at <path>`, `- Overwrote ...`, or
  `- Skipped ...`. Skipped `MEMORY.md` lines have no `--force` hint.
