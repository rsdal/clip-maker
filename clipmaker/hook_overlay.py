import numpy as np
from PIL import Image, ImageDraw, ImageFont

FONT_SIZE_RATIO = 0.085
MAX_TEXT_WIDTH_RATIO = 0.86
TOP_POSITION_RATIO = 0.18
STROKE_RATIO = 0.1
FADE_IN_SECONDS = 0.15
FADE_OUT_SECONDS = 0.4
LINE_SPACING_RATIO = 1.15


class HookOverlay:
    def __init__(self, text: str, size: tuple[int, int], font_path: str, visible_seconds: float):
        self._visible_seconds = visible_seconds
        self._region = None
        if text.strip():
            self._build(text.strip(), size, font_path)

    def apply(self, rgb: np.ndarray, seconds: float) -> None:
        opacity = self._opacity(seconds)
        if self._region is None or opacity <= 0.0:
            return
        top, bottom, left, right, colors, alpha = self._region
        blend = alpha * opacity
        target = rgb[top:bottom, left:right].astype(np.float32)
        rgb[top:bottom, left:right] = (target * (1.0 - blend) + colors * blend).astype(np.uint8)

    def _opacity(self, seconds: float) -> float:
        fade_in = min(1.0, seconds / FADE_IN_SECONDS)
        fade_out = min(1.0, (self._visible_seconds - seconds) / FADE_OUT_SECONDS)
        return max(0.0, min(fade_in, fade_out))

    def _build(self, text: str, size: tuple[int, int], font_path: str) -> None:
        width, height = size
        font = ImageFont.truetype(font_path, int(min(width, height) * FONT_SIZE_RATIO))
        stroke = max(2, int(font.size * STROKE_RATIO))
        lines = _wrap(text, font, int(width * MAX_TEXT_WIDTH_RATIO))
        layer = Image.new("RGBA", size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        y = int(height * TOP_POSITION_RATIO)
        for line in lines:
            line_width = draw.textlength(line, font=font)
            draw.text(((width - line_width) / 2, y), line, font=font, fill="white",
                      stroke_width=stroke, stroke_fill="black")
            y += int(font.size * LINE_SPACING_RATIO)
        self._region = _crop_region(layer)


def _wrap(text: str, font: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    lines: list[str] = []
    current = ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if current and font.getlength(trial) > max_width:
            lines.append(current)
            current = word
        else:
            current = trial
    return lines + [current]


def _crop_region(layer: Image.Image):
    box = layer.getbbox()
    if box is None:
        return None
    left, top, right, bottom = box
    pixels = np.asarray(layer.crop(box), dtype=np.float32)
    return top, bottom, left, right, pixels[..., :3], pixels[..., 3:4] / 255.0
