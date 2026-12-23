"""The app that macOS holds responsible for what pbi-agent does.

Permissions belong to the app pbi-agent was started from, such as Terminal.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys

# The outermost bundle: /Applications/Code.app/Contents/…/Helper.app -> Code
_BUNDLE = re.compile(r"/([^/]+)\.app/Contents/")


def host_app() -> str:
    """The app that started this process, or an empty string over SSH or tmux."""
    if sys.platform != "darwin":
        return ""
    listing = subprocess.run(
        ["/bin/ps", "-axo", "pid=,ppid=,comm="],
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    processes: dict[int, tuple[int, str]] = {}
    for line in listing.splitlines():
        pid, parent, command = line.split(None, 2)
        processes[int(pid)] = (int(parent), command)
    return _host_app(processes, os.getppid())


def _host_app(processes: dict[int, tuple[int, str]], pid: int) -> str:
    seen: set[int] = set()
    while pid in processes and pid not in seen:
        seen.add(pid)
        pid, command = processes[pid]
        bundle = _BUNDLE.search(command)
        # Python itself lives in a bundle, but it is not what the user started.
        if bundle is not None and bundle.group(1) != "Python":
            return bundle.group(1)
    return ""
