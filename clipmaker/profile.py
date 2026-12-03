import json
from dataclasses import dataclass
from pathlib import Path

DEFAULT_FONT = "C:/Windows/Fonts/segoeuib.ttf"


@dataclass(frozen=True)
class GameProfile:
    name: str
    bookmarks_folder: Path | None
    font_path: Path
    seconds_before_bookmark: float
    seconds_after_bookmark: float
    min_clip_seconds: float
    max_clip_seconds: float
    hook_seconds: float
    default_pan: float
    max_fps: float
    caption_preset: str
    caption_vocabulary: list[str]
    output_folder: Path


def load_profile(path: Path) -> GameProfile:
    raw = json.loads(path.read_text(encoding="utf-8"))
    base = path.parent
    return GameProfile(
        name=raw["name"],
        bookmarks_folder=_optional_path(base, raw.get("bookmarksFolder")),
        font_path=Path(raw.get("fontPath", DEFAULT_FONT)),
        seconds_before_bookmark=raw.get("secondsBeforeBookmark", 20.0),
        seconds_after_bookmark=raw.get("secondsAfterBookmark", 5.0),
        min_clip_seconds=raw.get("minClipSeconds", 15.0),
        max_clip_seconds=raw.get("maxClipSeconds", 45.0),
        hook_seconds=raw.get("hookSeconds", 2.5),
        default_pan=raw.get("defaultPan", 0.0),
        max_fps=raw.get("maxFps", 60.0),
        caption_preset=raw.get("captionPreset", "sono-box"),
        caption_vocabulary=raw.get("captionVocabulary", []),
        output_folder=_optional_path(base, raw.get("outputFolder")) or base / "clips",
    )


def _optional_path(base: Path, value: str | None) -> Path | None:
    if not value:
        return None
    path = Path(value)
    return (path if path.is_absolute() else base / path).resolve()
