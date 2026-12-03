import io

from PIL import Image, ImageDraw

from .draw import draw_state
from .preset import font_path_for, preset_from_json
from .timing import build_states
from .words import typed_words

SAMPLE_TEXT = "You have to get back there before it is too late"
SAMPLE_SIZE = (1080, 1920)
THUMBNAIL_SIZE = (360, 640)
SAMPLE_STATE_INDEX = 1
TOP_COLOR, BOTTOM_COLOR = (92, 74, 138), (44, 70, 52)


def sample_png(raw_preset: dict) -> bytes:
    """A small 9:16 picture of what a preset looks like, for the preset editor."""
    preset = preset_from_json(raw_preset)
    states = build_states(typed_words(SAMPLE_TEXT, 6.0), preset.words_per_group)
    state = states[min(SAMPLE_STATE_INDEX, len(states) - 1)]
    picture = _background()
    picture.alpha_composite(draw_state(state, preset, font_path_for(preset), SAMPLE_SIZE,
                                       (preset.x, preset.y)))
    buffer = io.BytesIO()
    picture.convert("RGB").resize(THUMBNAIL_SIZE, Image.LANCZOS).save(buffer, "PNG")
    return buffer.getvalue()


def _background() -> Image.Image:
    picture = Image.new("RGBA", SAMPLE_SIZE, TOP_COLOR + (255,))
    ImageDraw.Draw(picture).rectangle(
        (0, SAMPLE_SIZE[1] // 2, SAMPLE_SIZE[0], SAMPLE_SIZE[1]), fill=BOTTOM_COLOR + (255,))
    return picture
