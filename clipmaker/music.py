from dataclasses import dataclass
from pathlib import Path

import av

from .paths import PACKAGE_ROOT

MUSIC_FOLDER = PACKAGE_ROOT / "music"
MUSIC_EXTENSIONS = {".mp3", ".wav", ".m4a", ".ogg", ".flac"}
CREDIT_EXTENSION = ".txt"
MAX_CREDIT_CHARACTERS = 2000


@dataclass(frozen=True)
class Track:
    name: str
    seconds: float | None
    credit: bool


def list_tracks() -> list[Track]:
    if not MUSIC_FOLDER.is_dir():
        return []
    paths = sorted((path for path in MUSIC_FOLDER.iterdir() if _is_track(path)),
                   key=lambda path: path.name.lower())
    return [Track(path.name, _seconds(path), credit_path(path).is_file()) for path in paths]


def resolve_track(name: str) -> Path | None:
    """The music file called `name`, only if it sits directly in the music folder."""
    path = MUSIC_FOLDER / Path(name).name if name else None
    return path if path is not None and _is_track(path) else None


def credit_path(track: Path) -> Path:
    return track.with_suffix(CREDIT_EXTENSION)


def credit_text(name: str) -> str:
    track = resolve_track(name)
    if track is None or not credit_path(track).is_file():
        return ""
    text = credit_path(track).read_text(encoding="utf-8", errors="replace")
    return text.strip()[:MAX_CREDIT_CHARACTERS]


def track_stamp(name: str) -> str:
    """Changes when the chosen music file is replaced, edited or removed."""
    track = resolve_track(name)
    if track is None:
        return f"{name}:missing"
    stat = track.stat()
    return f"{name}:{stat.st_size}:{stat.st_mtime_ns}"


def _is_track(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() in MUSIC_EXTENSIONS


def _seconds(path: Path) -> float | None:
    try:
        with av.open(str(path)) as container:
            return container.duration / av.time_base if container.duration else None
    except (av.error.FFmpegError, OSError):
        return None
