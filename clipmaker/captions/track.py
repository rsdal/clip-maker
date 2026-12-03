import io
from collections import OrderedDict
from pathlib import Path

import numpy as np
from PIL import Image

from ..layer_blend import Region, blend, crop_region
from .draw import draw_state
from .preset import Preset
from .timing import State, build_states, state_at
from .words import Word

POP_SECONDS = 0.12
POP_START_SCALE = 0.8
POP_STEPS = 4
CACHE_LIMIT = 48


class CaptionTrack:
    """The captions of one clip at one output size, ready to blend onto frames."""

    def __init__(self, words: list[Word], preset: Preset, font_path: Path,
                 size: tuple[int, int], position: tuple[float, float]):
        self._preset = preset
        self._font_path = font_path
        self._size = size
        self._position = position
        self.states = build_states(words, preset.words_per_group)
        self._cache: OrderedDict[tuple[int, int], Region | None] = OrderedDict()

    def apply(self, rgb: np.ndarray, seconds: float) -> None:
        state = state_at(self.states, seconds)
        if state is None:
            return
        region = self._region(state, self._pop_step(state, seconds))
        if region is not None:
            blend(rgb, region)

    def preview_png(self, index: int) -> tuple[bytes, tuple[int, int, int, int]] | None:
        """The final picture of one state, cropped, plus its box (left, top, right, bottom)."""
        layer = draw_state(self.states[index], self._preset, self._font_path, self._size,
                           self._position)
        box = layer.getbbox()
        if box is None:
            return None
        buffer = io.BytesIO()
        layer.crop(box).save(buffer, "PNG")
        return buffer.getvalue(), box

    def _pop_step(self, state: State, seconds: float) -> int:
        if not self._preset.pop_in:
            return POP_STEPS
        progress = min(1.0, (seconds - state.group_start) / POP_SECONDS)
        return int(progress * POP_STEPS)

    def _region(self, state: State, step: int) -> Region | None:
        key = (id(state), step)
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        region = crop_region(self._scaled_layer(state, step))
        self._cache[key] = region
        if len(self._cache) > CACHE_LIMIT:
            self._cache.popitem(last=False)
        return region

    def _scaled_layer(self, state: State, step: int) -> Image.Image:
        layer = draw_state(state, self._preset, self._font_path, self._size, self._position)
        if step >= POP_STEPS:
            return layer
        scale = POP_START_SCALE + (1.0 - POP_START_SCALE) * step / POP_STEPS
        return _scale_about_center(layer, scale)


def _scale_about_center(layer: Image.Image, scale: float) -> Image.Image:
    box = layer.getbbox()
    if box is None:
        return layer
    piece = layer.crop(box)
    width, height = max(1, int(piece.width * scale)), max(1, int(piece.height * scale))
    piece = piece.resize((width, height), Image.BICUBIC)
    center_x, center_y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    result = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    result.paste(piece, (int(center_x - width / 2), int(center_y - height / 2)))
    return result
