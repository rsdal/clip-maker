from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .preset import Preset
from .timing import State
from .words import mask_profanity

LINE_SPACING_RATIO = 1.2
GLOW_BLUR_RATIO = 0.5
GLOW_PASSES = 2
MIN_FONT_PIXELS = 8


@dataclass(frozen=True)
class _Slot:
    text: str
    left: float
    middle: float
    width: float
    active: bool


def draw_state(state: State, preset: Preset, font_path: Path, size: tuple[int, int],
               position: tuple[float, float]) -> Image.Image:
    """Draws one caption picture as a full-frame transparent layer."""
    pixels = max(MIN_FONT_PIXELS, int(min(size) * preset.font_size))
    font = ImageFont.truetype(str(font_path), pixels)
    texts = [_display(text, preset) for text in state.words]
    slots = _place(texts, state.active, font, pixels, size, position, preset)
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    if preset.box_color:
        _composite(layer, size, lambda draw: _draw_block_box(draw, slots, pixels, preset))
    if preset.glow_color:
        _draw_glow(layer, size, slots, font, pixels, preset)
    if preset.shadow_color:
        _composite(layer, size, lambda draw: _draw_words(
            draw, slots, font, pixels, preset, shadow=True))
    _composite(layer, size, lambda draw: _draw_active_box(draw, slots, pixels, preset))
    _composite(layer, size, lambda draw: _draw_words(draw, slots, font, pixels, preset))
    return layer


def _display(text: str, preset: Preset) -> str:
    text = mask_profanity(text) if preset.mask_profanity else text
    return text.upper() if preset.uppercase else text


def _place(texts, active, font, pixels, size, position, preset) -> list[_Slot]:
    width, height = size
    space = font.getlength(" ") + pixels * preset.word_spacing
    # Every word reserves room for the enlarged highlight so words never touch or shift.
    widths = [font.getlength(text) * max(1.0, preset.active_scale) for text in texts]
    lines = _wrap(widths, space, width * preset.max_width)
    line_height = pixels * LINE_SPACING_RATIO
    top = position[1] * height - line_height * len(lines) / 2
    slots = []
    for row, line in enumerate(lines):
        line_width = sum(widths[i] for i in line) + space * (len(line) - 1)
        left = position[0] * width - line_width / 2
        middle = top + line_height * (row + 0.5)
        for index in line:
            slots.append(_Slot(texts[index], left, middle, widths[index], index == active))
            left += widths[index] + space
    return slots


def _wrap(widths, space, max_width) -> list[list[int]]:
    lines: list[list[int]] = [[]]
    used = 0.0
    for index, length in enumerate(widths):
        if lines[-1] and used + space + length > max_width:
            lines.append([])
            used = 0.0
        used += (space if lines[-1] else 0.0) + length
        lines[-1].append(index)
    return lines


def _composite(layer: Image.Image, size, paint) -> None:
    part = Image.new("RGBA", size, (0, 0, 0, 0))
    paint(ImageDraw.Draw(part))
    layer.alpha_composite(part)


def _draw_block_box(draw, slots, pixels, preset) -> None:
    padding = pixels * preset.box_padding
    draw.rounded_rectangle(
        (min(s.left for s in slots) - padding,
         min(s.middle for s in slots) - pixels * LINE_SPACING_RATIO / 2 - padding / 2,
         max(s.left + s.width for s in slots) + padding,
         max(s.middle for s in slots) + pixels * LINE_SPACING_RATIO / 2 + padding / 2),
        radius=pixels * preset.box_radius, fill=preset.box_color)


def _draw_active_box(draw, slots, pixels, preset) -> None:
    if not preset.active_box:
        return
    padding = pixels * preset.box_padding
    for slot in slots:
        if slot.active:
            half = pixels * preset.active_scale * 0.62
            draw.rounded_rectangle(
                (slot.left - padding, slot.middle - half, slot.left + slot.width + padding,
                 slot.middle + half),
                radius=pixels * preset.box_radius, fill=preset.active_box)


def _draw_glow(layer, size, slots, font, pixels, preset) -> None:
    glow = Image.new("RGBA", size, (0, 0, 0, 0))
    _draw_words(ImageDraw.Draw(glow), slots, font, pixels, preset, tint=preset.glow_color)
    glow = glow.filter(ImageFilter.GaussianBlur(pixels * preset.glow_radius * GLOW_BLUR_RATIO))
    for _ in range(GLOW_PASSES):
        layer.alpha_composite(glow)


def _draw_words(draw, slots, font, pixels, preset, shadow=False, tint="") -> None:
    stroke = int(round(pixels * preset.outline_width)) if preset.outline_color else 0
    offset = pixels * preset.shadow_offset if shadow else 0.0
    for slot in slots:
        word_font = _font_for(slot, font, preset)
        fill = _fill_for(slot, preset, shadow, tint)
        stroke_fill = fill if (shadow or tint) else (preset.outline_color or None)
        draw.text((slot.left + slot.width / 2 + offset, slot.middle + offset), slot.text,
                  font=word_font, fill=fill, anchor="mm", stroke_width=stroke if stroke_fill else 0,
                  stroke_fill=stroke_fill)


def _font_for(slot: _Slot, font: ImageFont.FreeTypeFont, preset: Preset):
    if slot.active and preset.active_scale != 1.0:
        return font.font_variant(size=int(font.size * preset.active_scale))
    return font


def _fill_for(slot: _Slot, preset: Preset, shadow: bool, tint: str) -> str:
    if shadow:
        return preset.shadow_color
    if tint:
        return tint
    return preset.active_color if slot.active and preset.active_color else preset.text_color
