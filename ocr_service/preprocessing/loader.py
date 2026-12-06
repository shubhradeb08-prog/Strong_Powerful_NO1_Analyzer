"""Image loading with EXIF orientation and pixel limits."""
from __future__ import annotations

import io
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

try:  # HEIC/HEIF support is optional
    import pillow_heif

    pillow_heif.register_heif_opener()
    HEIF_SUPPORTED = True
except Exception:  # pragma: no cover
    HEIF_SUPPORTED = False

# EXIF orientation tag value -> clockwise rotation degrees applied
_EXIF_ROTATION = {1: 0, 2: 0, 3: 180, 4: 180, 5: 90, 6: 90, 7: 270, 8: 270}


class ImageLoadError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class LoadedImage:
    bgr: np.ndarray
    original_size: tuple[int, int]  # (w, h) as stored, before EXIF transform
    exif_orientation: int
    rotation_deg: int
    dpi: float | None
    frame_index: int = 0


def load_images(data: bytes, max_pixels: int, max_frames: int) -> list[LoadedImage]:
    """Load every frame (multi-page TIFF) as an upright BGR array."""
    Image.MAX_IMAGE_PIXELS = max_pixels
    try:
        img = Image.open(io.BytesIO(data))
    except (UnidentifiedImageError, Image.DecompressionBombError) as e:
        code = "image_too_large" if isinstance(e, Image.DecompressionBombError) else "corrupt_file"
        raise ImageLoadError(code, "The image could not be opened.") from e

    frames: list[LoadedImage] = []
    n_frames = getattr(img, "n_frames", 1)
    if n_frames > max_frames:
        raise ImageLoadError("too_many_pages", f"The image has {n_frames} pages; the limit is {max_frames}.")
    for i in range(n_frames):
        try:
            img.seek(i)
            w, h = img.size
            if w * h > max_pixels:
                raise ImageLoadError("image_too_large", "The image dimensions exceed the configured limit.")
            orientation = 1
            try:
                orientation = int(img.getexif().get(0x0112, 1) or 1)
            except Exception:
                orientation = 1
            upright = ImageOps.exif_transpose(img.copy())
            dpi = None
            if isinstance(img.info.get("dpi"), tuple):
                try:
                    dpi = float(img.info["dpi"][0]) or None
                except (TypeError, ValueError):
                    dpi = None
            rgb = upright.convert("RGB")
            arr = np.asarray(rgb)[:, :, ::-1].copy()  # RGB -> BGR
            frames.append(
                LoadedImage(
                    bgr=arr,
                    original_size=(w, h),
                    exif_orientation=orientation,
                    rotation_deg=_EXIF_ROTATION.get(orientation, 0),
                    dpi=dpi,
                    frame_index=i,
                )
            )
        except ImageLoadError:
            raise
        except OSError as e:
            raise ImageLoadError("truncated_file", "The image is truncated or damaged.") from e
    return frames
