"""Inline visual examples shared with the web renderer contract tests."""

import json
from pathlib import Path
from typing import Any

EXAMPLES: dict[str, dict[str, Any]] = json.loads(
    Path(__file__).with_name("visual_examples.json").read_text(encoding="utf-8")
)
