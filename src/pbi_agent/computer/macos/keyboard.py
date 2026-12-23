"""Which key press types what, independent of any framework.

macOS shortcuts and typing depend on the keyboard layout: on AZERTY, the key that
types "a" is the one US keyboards label "q".
"""

from __future__ import annotations

from dataclasses import dataclass

SHIFT, CTRL, ALT, CMD = 1 << 17, 1 << 18, 1 << 19, 1 << 20
_NUMERIC_PAD, _FUNCTION = 1 << 21, 1 << 23
MODIFIER_FLAGS = {"shift": SHIFT, "ctrl": CTRL, "alt": ALT, "cmd": CMD}
MODIFIER_KEYS = ((CTRL, 59), (ALT, 58), (SHIFT, 56), (CMD, 55))

# name -> (key code, characters, extra flags)
_NAMED_KEYS: dict[str, tuple[int, str, int]] = {
    "enter": (36, "\r", 0),
    "tab": (48, "\t", 0),
    "space": (49, " ", 0),
    "backspace": (51, "\x7f", 0),
    "escape": (53, "\x1b", 0),
    "delete": (117, "\uf728", _FUNCTION),
    "home": (115, "\uf729", _FUNCTION),
    "end": (119, "\uf72b", _FUNCTION),
    "pageup": (116, "\uf72c", _FUNCTION),
    "pagedown": (121, "\uf72d", _FUNCTION),
    "left": (123, "\uf702", _FUNCTION | _NUMERIC_PAD),
    "right": (124, "\uf703", _FUNCTION | _NUMERIC_PAD),
    "down": (125, "\uf701", _FUNCTION | _NUMERIC_PAD),
    "up": (126, "\uf700", _FUNCTION | _NUMERIC_PAD),
}
_FUNCTION_KEY_CODES = (
    *(122, 120, 99, 118, 96, 97, 98, 100, 101, 109),
    *(103, 111, 105, 107, 113, 106, 64, 79, 80, 90),
)
for _index, _code in enumerate(_FUNCTION_KEY_CODES):
    _NAMED_KEYS[f"f{_index + 1}"] = (_code, chr(0xF704 + _index), _FUNCTION)


class KeyboardLayout:
    """What each key types with the layout the user has selected."""

    def __init__(self, typed: dict[tuple[int, int], str]) -> None:
        self._typed = typed
        self._keys: dict[str, tuple[int, int]] = {}
        for key, text in typed.items():
            self._keys.setdefault(text, key)

    def find(self, character: str) -> tuple[int, int] | None:
        """The key and the modifier flags that type ``character``."""
        return self._keys.get(character)

    def text(self, code: int, flags: int) -> str:
        return self._typed.get((code, flags), "")


@dataclass(frozen=True, slots=True)
class Keystroke:
    """One key press, with the characters and flags macOS reports for it."""

    code: int
    characters: str
    # The characters without modifiers other than Shift; shortcuts match these.
    plain: str
    flags: int
    # Typed text must arrive exactly, whatever Caps Lock says. Shortcuts must
    # not carry any: macOS would no longer match them to a menu.
    text: str = ""

    @classmethod
    def shortcut(
        cls, layout: KeyboardLayout, modifiers: tuple[str, ...], key: str
    ) -> Keystroke:
        flags = modifier_flags(modifiers)
        if key in _NAMED_KEYS:
            code, text, extra = _NAMED_KEYS[key]
            backtab = key == "tab" and flags & SHIFT
            return cls(code, "\x19" if backtab else text, text, flags | extra)
        if key.isalpha() and key.isupper():
            key, flags = key.lower(), flags | SHIFT
        code, needed = layout.find(key) or (0, 0)
        if not modifiers:
            flags |= needed
        # cmd+1 is matched by its character. It must not gain the Shift that
        # some layouts need to type digits.
        plain = layout.text(code, flags & SHIFT) if flags & SHIFT else key
        plain = plain or key
        controls = flags & CTRL and key.isascii() and key.isalpha()
        return cls(code, chr(ord(key) - 96) if controls else plain, plain, flags)

    @classmethod
    def typing(cls, layout: KeyboardLayout, cluster: str) -> Keystroke:
        if cluster in {"\n", "\t"}:
            return cls.shortcut(layout, (), "enter" if cluster == "\n" else "tab")
        code, flags = layout.find(cluster) or (0, 0)
        return cls(code, cluster, cluster, flags, text=cluster)


def modifier_flags(modifiers: tuple[str, ...]) -> int:
    return sum(MODIFIER_FLAGS[name] for name in modifiers)
