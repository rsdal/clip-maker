import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

MAX_START_MISMATCH_SECONDS = 120.0


@dataclass(frozen=True)
class Bookmark:
    time: float
    label: str
    source: str


def load_bookmarks(path: Path) -> list[Bookmark]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [
        Bookmark(item["time"], item.get("label", ""), item.get("source", "hotkey"))
        for item in raw["bookmarks"]
    ]


def find_sidecar(video: Path, video_seconds: float, folder: Path) -> Path | None:
    recording_start = _file_time(video) - video_seconds
    best_path, best_gap = None, MAX_START_MISMATCH_SECONDS
    for candidate in folder.glob("*.json"):
        gap = abs(_sidecar_start(candidate) - recording_start)
        if gap < best_gap:
            best_path, best_gap = candidate, gap
    return best_path


def _file_time(path: Path) -> float:
    return path.stat().st_mtime


def _sidecar_start(path: Path) -> float:
    raw = json.loads(path.read_text(encoding="utf-8"))
    started = datetime.fromisoformat(raw["startedUtc"].replace("Z", "+00:00"))
    return started.astimezone(timezone.utc).timestamp()
