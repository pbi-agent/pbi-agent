"""Replay pages and videos of saved browser recordings."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter
from fastapi import Path as FastAPIPath
from fastapi.responses import FileResponse, HTMLResponse

from pbi_agent.browser.cdp import BrowserError
from pbi_agent.browser.recording import RecordingInfo, find_recording, player_html
from pbi_agent.web.api.errors import not_found

router = APIRouter(prefix="/api/browser", tags=["browser"])

RecordingIdPath = Annotated[
    str,
    FastAPIPath(min_length=1, description="The browser recording identifier."),
]
# The page shows text from websites. An opaque origin keeps it away from this API.
_PLAYER_POLICY = (
    "sandbox allow-scripts allow-downloads; default-src 'none'; img-src data:; "
    "script-src 'unsafe-inline'; style-src 'unsafe-inline'"
)


@router.get("/recordings/{recording_id}", response_class=HTMLResponse)
def get_browser_recording(recording_id: RecordingIdPath) -> HTMLResponse:
    return HTMLResponse(
        player_html(_find(recording_id)),
        headers={
            "Content-Security-Policy": _PLAYER_POLICY,
            "Cache-Control": "no-store",
        },
    )


@router.get("/recordings/{recording_id}/video")
def get_browser_recording_video(recording_id: RecordingIdPath) -> FileResponse:
    info = _find(recording_id)
    if info.video is None:
        raise not_found("This recording has no exported video.")
    return FileResponse(
        info.video,
        media_type="video/mp4",
        headers={"Cache-Control": "no-store"},
        filename=f"{info.id}.mp4",
        content_disposition_type="inline",
    )


def _find(recording_id: str) -> RecordingInfo:
    try:
        return find_recording(recording_id)
    except BrowserError as exc:
        raise not_found("Recording not found.") from exc
