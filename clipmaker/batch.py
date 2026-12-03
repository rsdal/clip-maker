import json
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

BATCH_FILE = "batch.json"
CLIPS_FOLDER = "clips"
READY_FOLDER = "ready"
PORTRAIT_ASPECT = "9x16"
ASPECT_NAMES = (PORTRAIT_ASPECT, "16x9")

_SAVE_LOCK = threading.Lock()

PENDING = "pending"
APPROVED = "approved"
REJECTED = "rejected"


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
    status: str = PENDING
    rendered_with: str = ""
    rendering: bool = False
    error: str = ""

    def signature(self) -> str:
        return (f"{self.start:.3f}|{self.end:.3f}|{self.pan:.3f}|{self.tilt:.3f}"
                f"|{self.zoom:.3f}|{self.hook}")

    def is_rendered(self) -> bool:
        return self.rendered_with == self.signature()


@dataclass
class Batch:
    folder: Path
    game: str
    source: Path
    created_utc: str
    clips: list[Clip] = field(default_factory=list)

    def clip(self, clip_id: str) -> Clip:
        return next(clip for clip in self.clips if clip.id == clip_id)

    def clip_path(self, clip_id: str, aspect: str) -> Path:
        return self.folder / CLIPS_FOLDER / f"{clip_id}_{aspect}.mp4"

    def ready_folder(self) -> Path:
        return self.folder / READY_FOLDER

    def save(self) -> None:
        with _SAVE_LOCK:
            self.folder.mkdir(parents=True, exist_ok=True)
            data = {
                "game": self.game,
                "source": str(self.source),
                "createdUtc": self.created_utc,
                "clips": [asdict(clip) for clip in self.clips],
            }
            (self.folder / BATCH_FILE).write_text(json.dumps(data, indent=2), encoding="utf-8")

    def next_clip_id(self) -> str:
        numbers = [int(clip.id[1:]) for clip in self.clips]
        return f"c{max(numbers, default=0) + 1:03d}"


def new_batch(folder: Path, game: str, source: Path, clips: list[Clip]) -> Batch:
    created = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return Batch(folder, game, source, created, clips)


def load_batch(folder: Path) -> Batch:
    raw = json.loads((folder / BATCH_FILE).read_text(encoding="utf-8"))
    clips = [Clip(**item) for item in raw["clips"]]
    return Batch(folder, raw["game"], Path(raw["source"]), raw["createdUtc"], clips)
