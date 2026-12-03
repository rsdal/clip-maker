from dataclasses import dataclass

BACKGROUND_DOWNSCALE = 8
BACKGROUND_BLUR_SIGMA = 3
BACKGROUND_DIM = 0.6


@dataclass(frozen=True)
class Framing:
    scaled_width: int
    scaled_height: int
    visible_width: int
    visible_height: int
    offset_x: int
    offset_y: int
    paste_x: int
    paste_y: int
    needs_background: bool


def compute_framing(
    source_size: tuple[int, int],
    target_size: tuple[int, int],
    pan: float,
    tilt: float,
    zoom: float,
) -> Framing:
    source_width, source_height = source_size
    target_width, target_height = target_size
    cover_scale = max(target_width / source_width, target_height / source_height)
    scaled_width = _even(source_width * cover_scale * zoom)
    scaled_height = _even(source_height * cover_scale * zoom)
    visible_width = min(target_width, scaled_width)
    visible_height = min(target_height, scaled_height)
    return Framing(
        scaled_width=scaled_width,
        scaled_height=scaled_height,
        visible_width=visible_width,
        visible_height=visible_height,
        offset_x=_even_offset((scaled_width - visible_width) / 2 * (1 + pan)),
        offset_y=_even_offset((scaled_height - visible_height) / 2 * (1 + tilt)),
        paste_x=_even_offset((target_width - visible_width) / 2 * (1 + pan)),
        paste_y=_even_offset((target_height - visible_height) / 2 * (1 + tilt)),
        needs_background=visible_width < target_width or visible_height < target_height,
    )


def zoom_to_fit_width(source_size: tuple[int, int], target_size: tuple[int, int]) -> float:
    source_width, source_height = source_size
    target_width, target_height = target_size
    cover_scale = max(target_width / source_width, target_height / source_height)
    return (target_width / source_width) / cover_scale


def _even(value: float) -> int:
    return max(2, _even_offset(value))


def _even_offset(value: float) -> int:
    return int(round(value)) // 2 * 2
