"""Shared branding helpers for pbi-agent surfaces."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pbi_agent import __version__

if TYPE_CHECKING:
    from rich.console import Console

PBI_AGENT_ACCENT = "#1477E0"
PBI_AGENT_TAGLINE = ">_ work smart"
_LOGO = (
    "████▄  ████▄  ███",
    "█   █  █   █   █ ",
    "████▀  ████▄   █ ",
    "█      █   █   █ ",
    "█      ████▀  ███",
)


def print_startup(console: Console, target: str) -> None:
    """Keep the browser address intact when the logo won't fit beside it."""
    from rich.text import Text

    heading = Text("pbi-agent", style="bold")
    heading.append(f"  v{__version__}", style="dim not bold")
    address = Text("Open  ", style="cyan")
    address.append(target, style="bold underline default")
    stop = Text("Stop  ", style="cyan")
    stop.append("Ctrl+C", style="bold default")
    rows = (heading, Text(PBI_AGENT_TAGLINE, style="dim"), Text(), address, stop)
    width = len(_LOGO[0]) + 5 + max(row.cell_len for row in rows)
    if (
        not console.is_terminal
        or not console.encoding.lower().startswith("utf")
        or console.width < width
    ):
        console.print(heading)
        if address.cell_len > console.width:
            console.print(Text(target, style="bold underline"))
        else:
            console.print(address)
        console.print(stop)
        return

    console.print()
    for pixels, row in zip(_LOGO, rows, strict=True):
        line = Text()
        line.append(f"  {pixels}   ", style=f"bold {PBI_AGENT_ACCENT}")
        line.append(row)
        console.print(line)
    console.print()
