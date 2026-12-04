import json
import threading
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timezone
from pathlib import Path

BATCH_FILE = "shots.json"
PORTRAIT_ASPECT = "9x16"
ASPECT_NAMES = (PORTRAIT_ASPECT, "16x9")

_SAVE_LOCK = threading.Lock()


@dataclass
class Clip:
    id: str
    kind: str
    time: float
    label: str
    start: float
    end: float
    pan: float
    hook: str = ""
    tilt: float = 0.0
    zoom: float = 1.0
    selected: bool = True
    muted_tracks: list[int] = field(default_factory=list)
    captions: bool = False
    caption_source: str = "speech"
    caption_preset: str = ""
    caption_text: str = ""
    caption_x: float | None = None
    caption_y: float | None = None
    caption_edits: dict[str, str] = field(default_factory=dict)
    caption_16x9: bool = True
    music_track: str = ""
    music_volume: float = 0.25
    music_offset: float = 0.0
    music_fade_in: float = 0.5
    music_fade_out: float = 1.0
    music_duck: bool = True
    music_loop: bool = True
    rendered_with: str = ""
    rendering: bool = False
    error: str = ""

    def signature(self, captions_signature: str = "", music_signature: str = "") -> str:
        captions = [self.captions, self.caption_source, self.caption_preset, self.caption_text,
                    self.caption_x, self.caption_y, self.caption_edits, self.caption_16x9,
                    captions_signature]
        return (f"{self.start:.3f}|{self.end:.3f}|{self.pan:.3f}|{self.tilt:.3f}"
                f"|{self.zoom:.3f}|{self.hook}|{sorted(self.muted_tracks)}"
                f"|{json.dumps(captions, sort_keys=True)}{self._music_part(music_signature)}")

    def _music_part(self, music_signature: str) -> str:
        if not self.music_track:
            return ""
        music = [self.music_track, self.music_volume, self.music_offset, self.music_fade_in,
                 self.music_fade_out, self.music_duck, self.music_loop, music_signature]
        return f"|{json.dumps(music)}"


@dataclass
class Batch:
    folder: Path
    game: str
    source: Path
    created_utc: str
    clips: list[Clip] = field(default_factory=list)
    speech_track: int = 0

    def clip(self, clip_id: str) -> Clip:
        return next(clip for clip in self.clips if clip.id == clip_id)

    def clip_path(self, clip_id: str, aspect: str) -> Path:
        return self.folder / f"{self.source.stem}_{clip_id}_{aspect}.mp4"

    def music_path(self, clip_id: str) -> Path:
        return self.folder / f"{self.source.stem}_{clip_id}_{PORTRAIT_ASPECT}_music.mp4"

    def save(self) -> None:
        with _SAVE_LOCK:
            self.folder.mkdir(parents=True, exist_ok=True)
            data = {
                "game": self.game,
                "source": str(self.source),
                "createdUtc": self.created_utc,
                "speechTrack": self.speech_track,
                "clips": [asdict(clip) for clip in self.clips],
            }
            (self.folder / BATCH_FILE).write_text(json.dumps(data, indent=2), encoding="utf-8")

    def next_clip_id(self) -> str:
        numbers = [int(clip.id[1:]) for clip in self.clips]
        return f"c{max(numbers, default=0) + 1:03d}"


def new_batch(folder: Path, game: str, source: Path, clips: list[Clip]) -> Batch:
    created = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return Batch(folder, game, source, created, clips)


def load_batch(folder: Path) -> Batch | None:
    path = folder / BATCH_FILE
    if not path.is_file():
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    known = {item.name for item in fields(Clip)}
    clips = [Clip(**{key: value for key, value in item.items() if key in known})
             for item in raw["clips"]]
    for clip in clips:
        clip.rendering = False
    return Batch(folder, raw["game"], Path(raw["source"]), raw["createdUtc"], clips,
                 raw.get("speechTrack", 0))
