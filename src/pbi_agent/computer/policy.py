"""Which apps and windows the agent may not touch."""

from __future__ import annotations

from pbi_agent.computer import OWN_TITLE, OWN_WINDOW, PRIVACY_SETTINGS
from pbi_agent.computer.driver import App, DesktopError, Driver, Window

_BLOCKED = (
    "This app or window is blocked in Settings > Computer use. Do not work around "
    "it; tell the user."
)


class BlockedApps:
    def __init__(self, driver: Driver, names: tuple[str, ...]) -> None:
        self._driver = driver
        self._names = tuple(name.casefold() for name in names)

    def check_name(self, name: str) -> None:
        """Match "1Password" against "1Password 7" but not against "Passwords"."""
        name = name.casefold()
        if any(name == n or name.startswith(f"{n} ") for n in self._names):
            raise DesktopError(_BLOCKED)

    def check_app(self, app: App) -> None:
        for name in (app.name, *app.aliases, *app.parents):
            self.check_name(name)

    def check(self, window: Window | None) -> None:
        if window is None:
            return
        self.check_app(window.app)
        if OWN_WINDOW.casefold() in self._names and is_own_window(window.title):
            raise DesktopError(
                "That is pbi-agent's own window, which is blocked. Use another "
                "window, or open_app to bring another app to the front."
            )
        if (
            PRIVACY_SETTINGS.casefold() in self._names
            and self._driver.is_privacy_settings(window)
        ):
            raise DesktopError(_BLOCKED)

    def blocks(self, window: Window) -> bool:
        try:
            self.check(window)
        except DesktopError:
            return True
        return False


def is_own_window(title: str) -> bool:
    """Browsers put other text around the page title, each in its own way.

    The web UI marks its title with an invisible character. A project folder or
    a repository page with the same name does not have it.
    """
    return OWN_TITLE in title
