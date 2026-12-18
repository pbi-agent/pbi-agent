from pathlib import Path

import pytest

from pbi_agent.tools import registry
from pbi_agent.tools.read_media import handle
from pbi_agent.tools.types import ToolContext


def test_attach_workspace_image(tmp_path: Path) -> None:
    data = b"\x89PNG\r\n\x1a\nPNGDATA"
    (tmp_path / "chart.png").write_bytes(data)
    assert registry.get_tool_handler("read_media") is handle
    result = handle({"path": "chart.png"}, ToolContext(workspace_root=tmp_path))
    assert not result.is_error
    assert result.result == {
        "path": "chart.png",
        "mime_type": "image/png",
        "byte_count": len(data),
    }
    assert len(result.attachments) == 1
    assert result.attachments[0].byte_count == len(data)


@pytest.mark.parametrize("path", [None, "", ".", "missing.png", "fake.png"])
def test_media_errors_have_no_attachment(tmp_path: Path, path: str | None) -> None:
    (tmp_path / "fake.png").write_text("not an image")
    result = handle({"path": path}, ToolContext(workspace_root=tmp_path))
    assert result.is_error
    assert not result.attachments
