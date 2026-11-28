"""Image input helpers for supported raster formats."""

from pathlib import Path
from typing import Union

from PIL import Image


ImagePath = Union[str, Path]


def open_image(path: ImagePath) -> Image.Image:
    """Open an image, registering the JPEG XL Pillow plugin when needed."""
    source = Path(path)
    if source.suffix.lower() == ".jxl":
        try:
            import jxlpy.JXLImagePlugin  # noqa: F401  Registers JPEG XL with Pillow.
        except (ImportError, OSError) as exc:
            raise RuntimeError(
                "JPEG XL support is unavailable. Install uAtlasGen with its "
                "declared dependencies or run: python -m pip install jxlpy"
            ) from exc
    return Image.open(source)
