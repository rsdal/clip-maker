from dataclasses import dataclass

import numpy as np
from PIL import Image


@dataclass(frozen=True)
class Region:
    top: int
    bottom: int
    left: int
    right: int
    colors: np.ndarray
    alpha: np.ndarray


def crop_region(layer: Image.Image) -> Region | None:
    box = layer.getbbox()
    if box is None:
        return None
    left, top, right, bottom = box
    pixels = np.asarray(layer.crop(box), dtype=np.float32)
    return Region(top, bottom, left, right, pixels[..., :3], pixels[..., 3:4] / 255.0)


def blend(rgb: np.ndarray, region: Region, opacity: float = 1.0) -> None:
    weight = region.alpha * opacity
    target = rgb[region.top:region.bottom, region.left:region.right].astype(np.float32)
    rgb[region.top:region.bottom, region.left:region.right] = (
        target * (1.0 - weight) + region.colors * weight).astype(np.uint8)
