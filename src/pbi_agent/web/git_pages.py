"""Addresses of commits and branches on the web page of a git server."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import quote, urlsplit

from pbi_agent.web.git_command import run_git

ServerKind = Literal["github", "gitlab", "bitbucket", "gitea"]

# How git writes an address without a scheme, such as git@github.com:team/app.git.
_SHORT_SSH = re.compile(r"(?:[^@/]+@)?([^:/@]+):(?!//)(.+)")
# Part of the host name that tells which software runs there.
_KINDS: dict[str, ServerKind] = {
    "github": "github",
    "gitlab": "gitlab",
    "bitbucket": "bitbucket",
    "codeberg": "gitea",
    "forgejo": "gitea",
    "gitea": "gitea",
}
# Hosts for SSH over the HTTPS port, which have no pages.
_WEB_HOSTS = {
    "ssh.github.com": "github.com",
    "altssh.gitlab.com": "gitlab.com",
    "altssh.bitbucket.org": "bitbucket.org",
}
_COMMIT = {
    "github": "commit/{}",
    "gitlab": "-/commit/{}",
    "bitbucket": "commits/{}",
    "gitea": "commit/{}",
}
_COMPARE: dict[ServerKind, str] = {
    "github": "compare/{}...{}",
    "gitlab": "-/compare/{}...{}",
    "gitea": "compare/{}...{}",
}
_BRANCH = {
    "github": "tree/{}",
    "gitlab": "-/tree/{}",
    "bitbucket": "branch/{}",
    "gitea": "src/branch/{}",
}


@dataclass(frozen=True, slots=True)
class ServerPages:
    """Pages of a repository on a server whose addresses are known."""

    kind: ServerKind
    home: str

    def commit(self, commit_id: str) -> str:
        return f"{self.home}/{_COMMIT[self.kind].format(commit_id)}"

    def branch(self, name: str) -> str:
        return f"{self.home}/{_BRANCH[self.kind].format(quote(name))}"

    def compare(self, old: str, new: str) -> str | None:
        pattern = _COMPARE.get(self.kind)
        return f"{self.home}/{pattern.format(old, new)}" if pattern else None


def server_pages(root: Path, remote: str | None) -> ServerPages | None:
    """Return the pages of a remote, or None for a server that is not known."""
    if remote is None:
        return None
    found = run_git(root, "remote", "get-url", remote)
    if found.returncode != 0:
        return None
    return pages_of(found.stdout.decode(errors="replace").strip())


def pages_of(address: str) -> ServerPages | None:
    scheme = "https"
    if "://" in address:
        try:
            parts = urlsplit(address)
            host, port, path = parts.hostname or "", parts.port, parts.path
        except ValueError:
            return None
        if parts.scheme in ("http", "https"):
            scheme = parts.scheme
        else:
            # The port of another protocol says nothing about the web page.
            port = None
    elif short := _SHORT_SSH.fullmatch(address):
        host, port, path = short[1].lower(), None, short[2]
    else:
        return None
    path = path.strip("/").removesuffix(".git")
    labels = host.split(".")
    kind: ServerKind | None = next(
        (_KINDS[label] for label in labels if label in _KINDS), None
    )
    # A name without a dot is an alias of the SSH settings.
    if kind is None or len(labels) < 2 or "/" not in path:
        return None
    # User names and passwords of the address are left out on purpose.
    server = _WEB_HOSTS.get(host, host) + (f":{port}" if port else "")
    return ServerPages(kind, f"{scheme}://{server}/{quote(path)}")
