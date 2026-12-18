"""On-device speech-to-text: NVIDIA Parakeet TDT 0.6B v3 on NeMo-Speech.cpp.

NVIDIA's 8-bit GGUF of the model and the official prebuilt NeMo-Speech.cpp CPU
build for this platform are downloaded into ``~/.pbi-agent/stt-model`` once the
user picks the local engine. Each transcription is one short-lived
``nemo-speech transcribe`` process per audio piece. Memory grows with clip
length (measured: 0.8 GB for 10 s, 3.2 GB for 5 min), so longer recordings are
cut at quiet points and decoded one piece at a time.
"""

from __future__ import annotations

import array
import json
import logging
import os
import platform
import subprocess
import sys
import threading
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pbi_agent.local_assets import (
    LOCK_STALE_SECS,
    Asset,
    claim,
    download,
    extract,
    machine,
    part_path,
)
from pbi_agent.stt.base import (
    ResolvedSttProvider,
    SttConfigurationError,
    SttProviderError,
)
from pbi_agent.stt.registry import register_stt_backend

_log = logging.getLogger(__name__)

ROOT_ENV = "PBI_AGENT_STT_MODEL_DIR"

MODEL_FILE = "parakeet-tdt-0.6b-v3.q8_0.gguf"
# Pinned to a commit of NVIDIA's repository, so the content cannot change.
MODEL = Asset(
    url=(
        "https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3/resolve/"
        f"541d1f99c6b0c3cd0b11a95167540bb8edefd82b/{MODEL_FILE}"
    ),
    sha256="e3880d0aaaaf2c308ea2c35016b2b895c423eb3fda924c1b463d1c19b7f4d32e",
    size=713_975_456,
)

NEMO_SPEECH_VERSION = "0.3.1"
_RELEASE_URL = (
    "https://github.com/NVIDIA/NeMo-Speech.cpp/releases/download/"
    f"v{NEMO_SPEECH_VERSION}/nemo-speech-{NEMO_SPEECH_VERSION}-"
)
_WINDOWS_X64 = Asset(
    _RELEASE_URL + "windows-x86_64-cpu.zip",
    "18b422adc6866fcc0778c6505a5ea0bd5d4e10e4916cde6b8687b63ac25ae3c8",
    8_704_456,
)
# (platform.system(), machine) -> official NeMo-Speech.cpp CPU build. The
# Windows build ships its own VC++ runtime DLLs next to the executable.
_RUNTIMES: dict[tuple[str, str], Asset] = {
    ("Linux", "x64"): Asset(
        _RELEASE_URL + "linux-x86_64-cpu.tar.gz",
        "3613e32436ed8a760b6faafdb70121c53fe2a39341df33182fd946685d712e68",
        9_620_111,
    ),
    ("Linux", "arm64"): Asset(
        _RELEASE_URL + "linux-aarch64-cpu.tar.gz",
        "8d419001d733b0bda8611b38be3f4db13df2efe01d7f56c9be75f140877afdb5",
        9_075_313,
    ),
    ("Darwin", "arm64"): Asset(
        _RELEASE_URL + "macos-aarch64-cpu.tar.gz",
        "d829fedaf29a397c7ce2ff86761c465323efdeab1c61851e2b249cf8e8f85122",
        6_907_071,
    ),
    ("Darwin", "x64"): Asset(
        _RELEASE_URL + "macos-x86_64-cpu.tar.gz",
        "4cbb90da580458391f768f4f3c4cb3650b0e5837972f06a84e231923577bbc1a",
        7_754_922,
    ),
    ("Windows", "x64"): _WINDOWS_X64,
    # No Windows arm64 CPU build is published; Windows 11 on Arm runs the x64
    # build under emulation.
    ("Windows", "arm64"): _WINDOWS_X64,
}

_SAMPLE_RATE = 16_000
# Pieces are cut at the quietest 100 ms between 20 s and 30 s.
_MAX_PIECE_SECS = 30
_MIN_PIECE_SECS = 20
_QUIET_WINDOW_SECS = 0.1
_TRANSCRIBE_TIMEOUT_SECS = 180

LocalSttState = Literal["unsupported", "missing", "downloading", "ready", "failed"]


@dataclass(frozen=True, slots=True)
class LocalSttStatus:
    state: LocalSttState
    downloaded_bytes: int
    total_bytes: int
    error: str | None


_ensure_lock = threading.Lock()
_transcribe_lock = threading.Lock()
_last_error: str | None = None


def assets_root() -> Path:
    override = os.environ.get(ROOT_ENV)
    if override:
        return Path(override)
    return Path.home() / ".pbi-agent" / "stt-model"


def runtime_dir() -> Path:
    return assets_root() / f"nemo-speech-{NEMO_SPEECH_VERSION}"


def model_path() -> Path:
    return assets_root() / MODEL_FILE


def runtime_asset() -> Asset | None:
    return _RUNTIMES.get((platform.system(), machine() or ""))


def binary_path() -> Path | None:
    name = "nemo-speech.exe" if os.name == "nt" else "nemo-speech"
    directory = runtime_dir()
    if not directory.is_dir():
        return None
    # The builds also ship share/**/nemo-speech directories.
    return next((p for p in sorted(directory.rglob(name)) if p.is_file()), None)


def is_ready() -> bool:
    """True when audio can be transcribed right now. Files and directories
    only appear under their final names after their checksum was verified."""
    return binary_path() is not None and model_path().is_file()


def status() -> LocalSttStatus:
    runtime = runtime_asset()
    if runtime is None:
        return LocalSttStatus("unsupported", 0, 0, None)
    total = runtime.size + MODEL.size
    if is_ready():
        return LocalSttStatus("ready", total, total, None)
    root = assets_root()
    downloaded = _progress(runtime, root, binary_path() is not None) + _progress(
        MODEL, root, model_path().is_file()
    )
    if _ensure_lock.locked() or _lock_is_fresh(root / "download.lock"):
        return LocalSttStatus("downloading", downloaded, total, None)
    if _last_error is not None:
        return LocalSttStatus("failed", downloaded, total, _last_error)
    return LocalSttStatus("missing", downloaded, total, None)


def _progress(asset: Asset, root: Path, installed: bool) -> int:
    if installed:
        return asset.size
    archive = root / asset.url.rsplit("/", 1)[-1]
    for candidate in (archive, part_path(archive)):
        try:
            return min(candidate.stat().st_size, asset.size)
        except OSError:
            continue
    return 0


def _lock_is_fresh(lock_file: Path) -> bool:
    try:
        return time.time() - lock_file.stat().st_mtime < LOCK_STALE_SECS
    except OSError:
        return False


def start_download() -> None:
    """Fetch whatever is missing on a background thread."""
    if is_ready() or runtime_asset() is None or _ensure_lock.locked():
        return
    threading.Thread(
        target=ensure_assets, daemon=True, name="pbi-agent-stt-assets"
    ).start()


def ensure_assets() -> None:
    """Download whatever is missing. Blocking; run it off the event loop."""
    global _last_error
    runtime = runtime_asset()
    if runtime is None or is_ready():
        return
    if not _ensure_lock.acquire(blocking=False):
        return
    try:
        _last_error = None
        root = assets_root()
        root.mkdir(parents=True, exist_ok=True)
        lock_file = root / "download.lock"
        if not claim(lock_file):
            return  # another pbi-agent process is downloading
        try:
            if binary_path() is None:
                _install(runtime, runtime_dir(), lock_file)
            if not model_path().is_file():
                download(MODEL, model_path(), lock_file)
        finally:
            lock_file.unlink(missing_ok=True)
        _log.info("Local speech-to-text is ready.")
    except Exception as exc:
        _last_error = str(exc) or type(exc).__name__
        _log.warning("Local speech-to-text unavailable: %s", exc)
    finally:
        _ensure_lock.release()


def _install(asset: Asset, destination: Path, lock_file: Path) -> None:
    archive = assets_root() / asset.url.rsplit("/", 1)[-1]
    download(asset, archive, lock_file)
    lock_file.touch()
    extract(archive, destination)
    archive.unlink(missing_ok=True)


def split_wav(wav_path: Path, directory: Path) -> list[Path]:
    """Cut a 16 kHz mono 16-bit WAV into pieces of at most 30 s, each cut
    placed in the quietest moment of the last 10 s. Short audio is returned
    as is."""
    with wave.open(str(wav_path), "rb") as source:
        rate = source.getframerate()
        frame_count = source.getnframes()
        max_frames = _MAX_PIECE_SECS * rate
        if frame_count <= max_frames:
            return [wav_path]
        samples = array.array("h")
        samples.frombytes(source.readframes(frame_count))
    if sys.byteorder == "big":
        samples.byteswap()

    window = max(int(_QUIET_WINDOW_SECS * rate), 1)
    pieces: list[Path] = []
    start = 0
    while start < len(samples):
        end = len(samples)
        if end - start > max_frames:
            end = _quietest_cut(
                samples, start + _MIN_PIECE_SECS * rate, start + max_frames, window
            )
        piece = samples[start:end]
        if sys.byteorder == "big":
            piece.byteswap()
        path = directory / f"piece-{len(pieces):03d}.wav"
        with wave.open(str(path), "wb") as target:
            target.setnchannels(1)
            target.setsampwidth(2)
            target.setframerate(rate)
            target.writeframes(piece.tobytes())
        pieces.append(path)
        start = end
    return pieces


def _quietest_cut(samples: array.array, low: int, high: int, window: int) -> int:
    best_start, best_energy = low, None
    for window_start in range(low, high - window + 1, window):
        energy = sum(map(abs, samples[window_start : window_start + window]))
        if best_energy is None or energy < best_energy:
            best_start, best_energy = window_start, energy
    return best_start + window // 2


def _transcribe_piece(binary: Path, model: Path, wav_path: Path) -> str:
    command = [
        str(binary),
        "transcribe",
        str(wav_path),
        # Options take their value as the next argument; "--model=..." fails.
        "--model",
        str(model),
        "--device",
        "cpu",
        "--no-warmup",
        "--quiet",
        "--json",
    ]
    try:
        completed = subprocess.run(
            command,
            check=False,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=_TRANSCRIBE_TIMEOUT_SECS,
            encoding="utf-8",
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise SttProviderError("Local speech-to-text timed out.") from exc
    except OSError as exc:
        raise SttProviderError(f"Local speech-to-text could not start: {exc}") from exc
    if completed.returncode != 0:
        _log.debug("nemo-speech output: %s", completed.stderr[-2000:])
        raise SttProviderError(
            f"Local speech-to-text failed (exit code {completed.returncode}). "
            "Long recordings can run out of memory."
        )
    # With --json, stdout holds only the result object.
    try:
        payload = json.loads(completed.stdout)
    except ValueError:
        payload = None
    if isinstance(payload, dict) and isinstance(payload.get("text"), str):
        return payload["text"].strip()
    raise SttProviderError("Local speech-to-text returned no transcript.")


class LocalSttBackend:
    kind = "local"

    def transcribe(self, wav_path: Path, provider: ResolvedSttProvider) -> str:
        del provider
        binary, model = binary_path(), model_path()
        if binary is None or not model.is_file():
            raise SttConfigurationError(_not_ready_message())
        pieces = split_wav(wav_path, wav_path.parent)
        with _transcribe_lock:
            texts = [_transcribe_piece(binary, model, piece) for piece in pieces]
        return " ".join(text for text in texts if text)


def _not_ready_message() -> str:
    current = status()
    if current.state == "unsupported":
        return "On-device speech-to-text is not available for this platform."
    if current.state == "downloading":
        percent = 100 * current.downloaded_bytes // max(current.total_bytes, 1)
        return (
            "The on-device speech model is still downloading "
            f"({percent}%). Try again shortly."
        )
    start_download()
    if current.state == "failed":
        return (
            f"The on-device speech model download failed ({current.error}). "
            "Retrying now."
        )
    return "The on-device speech model is not installed yet. Downloading it now."


register_stt_backend(LocalSttBackend())
