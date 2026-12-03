import json
import re
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from ..paths import PACKAGE_ROOT

PRESETS_FOLDER = PACKAGE_ROOT / "presets"
FONTS_FOLDER = PACKAGE_ROOT / "fonts"
FONT_EXTENSIONS = {".ttf", ".otf"}
FALLBACK_FONT = Path("C:/Windows/Fonts/segoeuib.ttf")
SLUG_PATTERN = re.compile(r"[^a-z0-9]+")


@dataclass(frozen=True)
class Preset:
    name: str
    font: str = ""
    font_size: float = 0.085
    uppercase: bool = True
    text_color: str = "#FFFFFF"
    outline_color: str = "#000000"
    outline_width: float = 0.12
    shadow_color: str = ""
    shadow_offset: float = 0.05
    glow_color: str = ""
    glow_radius: float = 0.25
    words_per_group: int = 3
    max_lines: int = 2
    max_width: float = 0.86
    word_spacing: float = 0.2
    active_color: str = "#FFFFFF"
    active_box: str = ""
    active_scale: float = 1.0
    box_color: str = ""
    box_padding: float = 0.3
    box_radius: float = 0.3
    pop_in: bool = True
    mask_profanity: bool = False
    x: float = 0.5
    y: float = 0.42

    def to_json(self) -> dict:
        return {_camel(key): value for key, value in asdict(self).items()}


def preset_from_json(raw: dict) -> Preset:
    known = {field.name for field in fields(Preset)}
    values = {_snake(key): value for key, value in raw.items() if _snake(key) in known}
    return Preset(**values)


def list_presets() -> dict[str, Preset]:
    found: dict[str, Preset] = {}
    for path in sorted(PRESETS_FOLDER.glob("*.json")):
        try:
            found[path.stem] = preset_from_json(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            continue
    return found


def slug_for(name: str) -> str:
    return SLUG_PATTERN.sub("-", name.lower()).strip("-") or "preset"


def save_preset(raw: dict, slug: str | None = None) -> str:
    """Writes presets/<slug>.json; without a slug the file is named after the preset."""
    preset = preset_from_json(raw)
    slug = slug_for(slug) if slug else slug_for(preset.name)
    PRESETS_FOLDER.mkdir(parents=True, exist_ok=True)
    (PRESETS_FOLDER / f"{slug}.json").write_text(
        json.dumps(preset.to_json(), indent=2), encoding="utf-8")
    return slug


def list_fonts() -> list[str]:
    if not FONTS_FOLDER.is_dir():
        return []
    return sorted(path.name for path in FONTS_FOLDER.iterdir()
                  if path.suffix.lower() in FONT_EXTENSIONS)


def font_path_for(preset: Preset) -> Path:
    candidate = FONTS_FOLDER / preset.font
    return candidate if preset.font and candidate.is_file() else FALLBACK_FONT


def _camel(name: str) -> str:
    head, *rest = name.split("_")
    return head + "".join(part.capitalize() for part in rest)


def _snake(name: str) -> str:
    return re.sub(r"([A-Z])", lambda match: "_" + match.group(1).lower(), name)
