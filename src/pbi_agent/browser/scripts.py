"""JavaScript that runs inside pages."""

from __future__ import annotations

from typing import Any

_MAX_ERROR_LINES = 4

# this: element. Say why a click would not do what was asked, if so.
CLICK_PROBLEM = """function () {
  if (this.localName === 'select' && !this.multiple && this.size <= 1) {
    return 'is a native drop-down. Use action "type" with the text of an option';
  }
  const box = [...this.getClientRects()].find((r) => r.width > 1 && r.height > 1);
  if (!box) return null;
  const mid = (start, end, size) => (Math.max(start, 0) + Math.min(end, size)) / 2;
  const x = mid(box.left, box.right, innerWidth);
  const y = mid(box.top, box.bottom, innerHeight);
  const hit = this.getRootNode().elementFromPoint?.(x, y);
  if (!hit || this.contains(hit) || hit.contains(this)) return null;
  if (hit.closest('label')?.control === this) return null;
  const text = (hit.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 60);
  const id = hit.id ? '#' + hit.id : '';
  const names = [...hit.classList].slice(0, 2).map((name) => '.' + name).join('');
  const cover = `<${hit.localName}${id}${names}>` + (text ? ` "${text}"` : '');
  return `is covered by ${cover}. Close or move that first, or click by x,y`;
}"""

# Resolves once the page is drawn as it is now. Hidden pages may never draw.
DRAWN = """new Promise((done) => {
  requestAnimationFrame(() => requestAnimationFrame(done));
  setTimeout(done, 3000);
}).then(() => true)"""

# this: element without a clickable area.
ACTIVATE = """function () {
  if (this.localName !== 'option') return this.click();
  this.selected = true;
  const select = this.closest('select');
  for (const type of ['input', 'change']) {
    select?.dispatchEvent(new Event(type, { bubbles: true }));
  }
}"""

# this: element, text: new content. Set what keys cannot; otherwise select the
# old content for typing over it. Return "done", "ready", "click" or a problem,
# which must not repeat the text: recordings keep it.
PREPARE_FIELD = """function (text) {
  const changed = () => {
    for (const type of ['input', 'change']) {
      this.dispatchEvent(new Event(type, { bubbles: true }));
    }
    return 'done';
  };
  if (this.disabled) return 'it is disabled';
  if (this.readOnly) return 'it is read-only';
  if (this.type === 'file') return 'it is a file input, so use action "upload"';
  if (this.localName === 'select') {
    const wanted = text.trim().toLowerCase();
    const options = [...this.options];
    const label = (option) => option.label.trim().toLowerCase();
    const option = options.find((o) => label(o) === wanted)
      ?? options.find((o) => o.value.toLowerCase() === wanted);
    if (!option) {
      const names = options.slice(0, 30).map((o) => o.label.trim()).join(' | ');
      return `it has no such option, only ${names}`;
    }
    option.selected = true;
    return changed();
  }
  const picker = ['color', 'date', 'datetime-local', 'month', 'range', 'time', 'week'];
  if (this.localName === 'input' && picker.includes(this.type)) {
    const { set } = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value');
    const previous = this.value;
    set.call(this, text);
    if (this.value || !text) return changed();
    set.call(this, previous);
    return `the text is not a valid ${this.type} value`;
  }
  this.focus();
  if (typeof this.select === 'function') {
    this.select();
    return 'ready';
  }
  if (!this.isContentEditable) return 'click';
  this.ownerDocument.getSelection().selectAllChildren(this);
  return 'ready';
}"""

# this: field. Passwords are never read back.
READ_FIELD = """function () {
  if (this.type === 'password') return null;
  return this.value ?? (this.isContentEditable ? this.innerText : null);
}"""

IS_SHOWN = """(text, selector) => {
  if (text !== null) return document.body?.innerText.includes(text) ?? false;
  const element = document.querySelector(selector);
  return element?.checkVisibility({ visibilityProperty: true }) ?? false;
}"""

TO_JSON = """function () {
  return JSON.stringify(this, (key, value) => {
    if (value instanceof Map) return Object.fromEntries(value);
    return value instanceof Set ? [...value] : value;
  });
}"""

SCROLL_POSITION = """(() => {
  const page = document.scrollingElement ?? document.documentElement;
  return [scrollY, innerHeight, page.scrollHeight].map(Math.round);
})()"""


class NotAnExpression(Exception):
    """The code needs to run as statements instead."""


def wrap(code: str) -> str:
    return f"(async () => {{ {code}\n}})()"


def wrap_element(code: str, statements: bool) -> str:
    body = code if statements else f"return ({code}\n);"
    return f"async function () {{ const el = this; {body}\n}}"


def parse_only(code: str, *, in_element: bool) -> str:
    """Return a script that parses ``code`` as an expression but never runs it."""
    if in_element:
        return f"({wrap_element(code, statements=False)})"
    return f"if (false) {{\n{code}\n}}"


def is_syntax_error(reply: dict[str, Any]) -> bool:
    exception = (reply.get("exceptionDetails") or {}).get("exception") or {}
    return exception.get("className") == "SyntaxError"


def error_text(details: dict[str, Any]) -> str:
    exception = details.get("exception") or {}
    text = exception.get("description") or exception.get("value") or details.get("text")
    return "\n".join(str(text).splitlines()[:_MAX_ERROR_LINES])
