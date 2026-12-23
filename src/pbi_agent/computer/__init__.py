"""Desktop control for the ``computer`` tool (macOS and Windows).

The tool handler talks to a separate helper process. Only the helper touches
the desktop: it needs its own main thread, may be killed at any time, and holds
a per-user lock so one controller exists at once.
"""

from __future__ import annotations

import os
import sys

from pbi_agent.workspace_context import SANDBOX_ENV

TOOL_NAME = "computer"
# Two entries of the blocked list that are windows rather than apps.
OWN_WINDOW = "pbi-agent"
# The title in webapp/index.html, which ends with a zero-width space.
OWN_TITLE = f"{OWN_WINDOW}\u200b"
PRIVACY_SETTINGS = "Privacy & Security settings"
DEFAULT_BLOCKED_APPS = (
    OWN_WINDOW,
    PRIVACY_SETTINGS,
    "1Password",
    "Bitwarden",
    "Dashlane",
    "KeePass",
    "KeePassXC",
    "Keeper Password Manager",
    "Keychain Access",
    "LastPass",
    "NordPass",
    "Passwords",
    "Proton Pass",
    "Windows Security",
)


def is_supported() -> bool:
    return sys.platform in {"darwin", "win32"} and not os.environ.get(SANDBOX_ENV)
