"""Image input helpers for supported raster formats."""

from pathlib import Path
from typing import Union

from PIL import Image

from uatlasgen.errors import ImageLoadError

ImagePath = Union[str, Path]

SUPPORTED_EXTENSIONS = {
    ".bmp",
    ".gif",
    ".jpeg",
    ".jpg",
    ".jxl",
    ".png",
    ".tga",
    ".tif",
    ".tiff",
    ".webp",
}


def _register_jxl_plugin() -> None:
    """Register an available JPEG XL Pillow plugin.

    ``jxlpy`` is preferred because it is MIT-licensed. ``pillow-jxl-plugin`` is
    used as a prebuilt-wheel fallback and is GPL-3.0-or-later.
    """
    try:
        import jxlpy.JXLImagePlugin  # noqa: F401  Registers JPEG XL with Pillow.

        return
    except (ImportError, OSError):
        pass
    try:
        import pillow_jxl  # noqa: F401  Registers JPEG XL with Pillow.

        return
    except (ImportError, OSError) as exc:
        raise RuntimeError(
            "JPEG XL support is unavailable. Install an optional decoder with "
            "'python -m pip install \"uatlasgen[jxl]\"' (jxlpy, MIT) or "
            "'python -m pip install \"uatlasgen[jxl-gpl]\"' (prebuilt wheels, GPL-3.0-or-later)."
        ) from exc


def open_image(path: ImagePath) -> Image.Image:
    """Open an image, registering a JPEG XL Pillow plugin when needed."""
    source = Path(path)
    if source.suffix.lower() == ".jxl":
        try:
            _register_jxl_plugin()
        except RuntimeError as exc:
            raise RuntimeError("cannot open '%s': %s" % (source, exc)) from exc
    try:
        return Image.open(source)
    except OSError as exc:
        raise ImageLoadError(str(exc)) from exc
