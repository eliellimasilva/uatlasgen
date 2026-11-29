"""Atlas composition from component color maps.

This module is the bridge between ``create`` and ``collage``: every component
listed in a component manifest is cut out of its color map (keyed by the unique
component color) and packed through :func:`uatlasgen.core.atlas.build_atlas`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Optional, Union, cast

from PIL import Image, ImageChops

from uatlasgen.core.atlas import BuiltAtlas, build_atlas
from uatlasgen.core.manifest import Bounds, ComponentManifest
from uatlasgen.core.schema import read_manifest, validate_manifest
from uatlasgen.errors import ManifestError
from uatlasgen.imaging.io import ImagePath, open_image

ComponentManifestSource = Union[ComponentManifest, Mapping[str, Any], str, Path]

_ZERO_MASK = [255] + [0] * 255


def _parse_hex_color(value: Any) -> tuple[int, int, int]:
    if not isinstance(value, str) or len(value) != 7 or not value.startswith("#"):
        raise ValueError("expected an RGB hex color such as #1F2E3D, got %r" % (value,))
    try:
        return (int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16))
    except ValueError as exc:
        raise ValueError("expected an RGB hex color such as #1F2E3D, got %r" % (value,)) from exc


def _parse_component_color(value: Any, component_id: int) -> tuple[int, int, int]:
    try:
        return _parse_hex_color(value)
    except ValueError as exc:
        raise ManifestError("component %d has an invalid color: %r" % (component_id, value)) from exc


def _component_image(crop: Image.Image, color: tuple[int, int, int], component_id: int) -> Image.Image:
    """Keep only the pixels of the component's unique color, preserving alpha."""
    difference = ImageChops.difference(crop.convert("RGB"), Image.new("RGB", crop.size, color))
    red, green, blue = difference.split()
    mask = ImageChops.add(ImageChops.add(red, green), blue).point(_ZERO_MASK)
    if mask.getbbox() is None:
        raise ManifestError(
            "component %d color %s is not present within its bounds" % (component_id, "#%02X%02X%02X" % color)
        )
    output = Image.new("RGBA", crop.size, (0, 0, 0, 0))
    output.paste(crop, (0, 0), mask)
    return output


def _load_component_manifest(manifest: ComponentManifestSource) -> ComponentManifest:
    if isinstance(manifest, (str, Path)):
        return cast(ComponentManifest, read_manifest(manifest, "component"))
    validate_manifest(dict(manifest), "component")
    return cast(ComponentManifest, manifest)


def extract_component_images(color_map: Image.Image, manifest: Mapping[str, Any]) -> list[tuple[str, Image.Image]]:
    """Cut each manifest component out of a color map as a transparent RGBA image.

    Returns ``(filename, image)`` pairs named after the component id, keeping
    the source alpha of every matched pixel and clearing all other pixels.

    When the manifest records a background color, a component that shares it is
    rejected: its pixels would be indistinguishable from background pixels that
    fill the gaps inside its bounds. Color maps built by ``uatlasgen create``
    never assign the background color to a component, so this only affects
    manifests produced by older versions or edited by hand.
    """
    width, height = color_map.size
    size = manifest.get("image") or {}
    if (size.get("width"), size.get("height")) != (width, height):
        raise ManifestError(
            "color map is %dx%d but the component manifest describes %sx%s"
            % (width, height, size.get("width"), size.get("height"))
        )
    background = (manifest.get("settings") or {}).get("background")
    if background is None:
        background_color: Optional[tuple[int, int, int]] = None
    else:
        try:
            background_color = _parse_hex_color(background)
        except ValueError as exc:
            raise ManifestError("component manifest has an invalid background color: %r" % (background,)) from exc
    components = manifest.get("components") or []
    if not components:
        raise ManifestError("component manifest has no components")
    extracted: list[tuple[str, Image.Image]] = []
    seen_ids: set[int] = set()
    for entry in components:
        component_id = int(entry["id"])
        if component_id in seen_ids:
            raise ManifestError("component manifest repeats component id %d" % component_id)
        seen_ids.add(component_id)
        bounds: Bounds = entry["bounds"]
        x, y = int(bounds["x"]), int(bounds["y"])
        box_width, box_height = int(bounds["width"]), int(bounds["height"])
        if x < 0 or y < 0 or box_width <= 0 or box_height <= 0:
            raise ManifestError("component %d has out-of-range bounds" % component_id)
        if x + box_width > width or y + box_height > height:
            raise ManifestError("component %d bounds exceed the color map" % component_id)
        color = _parse_component_color(entry["color"], component_id)
        if color == background_color:
            raise ManifestError(
                "component %d uses the background color %s; regenerate the color map "
                "so component colors avoid the background" % (component_id, background)
            )
        crop = color_map.crop((x, y, x + box_width, y + box_height))
        extracted.append(("component_%d.png" % component_id, _component_image(crop, color, component_id)))
    return extracted


def build_atlas_from_components(
    color_map: Union[ImagePath, Image.Image],
    *,
    manifest: Optional[ComponentManifestSource] = None,
    atlas_name: str = "atlas.png",
    padding: int = 0,
    allow_rotation: bool = False,
    filling_position: int = 0,
    size: Optional[tuple[int, int]] = None,
    extrude: int = 0,
    trim: bool = False,
    trim_threshold: int = 0,
    rotate: int = 0,
    flip: str = "none",
    pot: bool = False,
) -> BuiltAtlas:
    """Pack every component of a color map into an in-memory atlas.

    ``color_map`` may be an image path or an opened Pillow image. ``manifest``
    accepts a validated component manifest, a manifest dictionary, or a path;
    for a color-map path it defaults to the sibling ``.json`` file. Extra
    packing options behave exactly as in :func:`uatlasgen.core.atlas.build_atlas`.
    """
    if isinstance(color_map, Image.Image):
        image = color_map.convert("RGBA")
        default_manifest = None
    else:
        color_map_path = Path(color_map)
        with open_image(color_map_path) as opened:
            image = opened.convert("RGBA")
            image.load()
        default_manifest = color_map_path.with_suffix(".json")
    if manifest is None:
        manifest = default_manifest
    if manifest is None:
        raise ValueError("manifest is required when the color map is a Pillow image")
    entries = extract_component_images(image, _load_component_manifest(manifest))
    names = [name for name, _ in entries]
    images = [item for _, item in entries]
    return build_atlas(
        images,
        names=names,
        atlas_name=atlas_name,
        padding=padding,
        allow_rotation=allow_rotation,
        filling_position=filling_position,
        size=size,
        extrude=extrude,
        trim=trim,
        trim_threshold=trim_threshold,
        rotate=rotate,
        flip=flip,
        pot=pot,
    )


__all__ = ["build_atlas_from_components", "extract_component_images"]
