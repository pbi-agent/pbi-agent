from __future__ import annotations

import pytest

from pbi_agent.web.git_pages import pages_of


@pytest.mark.parametrize(
    ("address", "commit"),
    [
        ("git@github.com:team/app.git", "https://github.com/team/app/commit/c1"),
        ("https://github.com/team/app", "https://github.com/team/app/commit/c1"),
        (
            "ssh://git@ssh.github.com:443/team/app.git",
            "https://github.com/team/app/commit/c1",
        ),
        (
            "https://github.example.com:8443/team/app.git/",
            "https://github.example.com:8443/team/app/commit/c1",
        ),
        (
            "git@gitlab.com:group/sub/app.git",
            "https://gitlab.com/group/sub/app/-/commit/c1",
        ),
        ("git@bitbucket.org:team/app.git", "https://bitbucket.org/team/app/commits/c1"),
        (
            "https://codeberg.org/team/app.git",
            "https://codeberg.org/team/app/commit/c1",
        ),
    ],
)
def test_pages_of_known_servers(address: str, commit: str) -> None:
    pages = pages_of(address)
    assert pages is not None
    assert pages.commit("c1") == commit


def test_an_address_never_gives_away_its_password() -> None:
    pages = pages_of("https://kim:secret-token@github.com/team/app.git")
    assert pages is not None
    assert pages.home == "https://github.com/team/app"


@pytest.mark.parametrize(
    "address",
    [
        "/srv/git/github/app.git",
        "../github.com/app",
        "C:\\code\\app",
        "file:///srv/github.com/app.git",
        "git@git.example.com:team/app.git",
        "https://evil.example.com/github.com/app.git",
        "https://notgithub.com/team/app.git",
        # An alias of the SSH settings does not tell the real host.
        "github:team/app.git",
        "https://github.com:port/team/app.git",
        "",
    ],
)
def test_other_addresses_get_no_guess(address: str) -> None:
    assert pages_of(address) is None


def test_branches_and_comparisons() -> None:
    github = pages_of("git@github.com:team/app.git")
    gitlab = pages_of("git@gitlab.com:team/app.git")
    bitbucket = pages_of("git@bitbucket.org:team/app.git")
    assert github and gitlab and bitbucket
    assert github.branch("fix/a#1") == "https://github.com/team/app/tree/fix/a%231"
    assert gitlab.compare("a", "b") == "https://gitlab.com/team/app/-/compare/a...b"
    assert bitbucket.compare("a", "b") is None
