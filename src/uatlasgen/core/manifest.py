"""JSON manifest serialization."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Optional, TypedDict

from uatlasgen.core.components import Component
from uatlasgen.errors import ManifestError


class Size(TypedDict):
    width: int
    height: int


class Bounds(TypedDict):
    x: int
    y: int
    width: int
    height: int


class UV(TypedDict):
    x: float
    y: float
    width: float
    height: float


class AtlasInfo(TypedDict):
    file: str
    width: int
    height: int
    padding: int
    extrude: int


class AtlasSettings(TypedDict, total=False):
    filling_position: int
    allow_rotation: bool
    max_size: Size
    auto_size: bool
    trim: bool
    trim_threshold: int
    rotate: int
    flip: str
    pot: bool


class AtlasElement(TypedDict, total=False):
    id: int
    source: str
    source_size: Size
    bounds: Bounds
    uv: UV
    rotation: int
    flip: str
    trim: Bounds


class AtlasManifest(TypedDict):
    format: str
    version: str
    type: str
    atlas: AtlasInfo
    settings: AtlasSettings
    elements: list[AtlasElement]


class ComponentSettings(TypedDict):
    threshold: int
    connectivity: int
    background: Optional[str]
    mode: str
    edge_trim: int


class ComponentEntry(TypedDict):
    id: int
    color: str
    bounds: Bounds
    pixels: int


class ComponentManifest(TypedDict):
    format: str
    version: str
    source: str
    color_map: str
    image: Size
    settings: ComponentSettings
    components: list[ComponentEntry]


def build_component_manifest(
    components: list[Component],
    width: int,
    height: int,
    threshold: int,
    connectivity: int,
    background: Optional[str],
    source_name: str,
    color_map_name: str,
    colors: dict[int, str],
    *,
    mode: str = "connected",
    edge_trim: int = 0,
) -> ComponentManifest:
    """Build the stable, JSON-serializable component manifest structure."""
    background_value = None if background is None else "#" + background.lstrip("#").upper()
    return {
        "format": "uAtlasGen.ComponentManifest",
        "version": "1.0",
        "source": source_name,
        "color_map": color_map_name,
        "image": {"width": width, "height": height},
        "settings": {
            "threshold": threshold,
            "connectivity": connectivity,
            "background": background_value,
            "mode": mode,
            "edge_trim": edge_trim,
        },
        "components": [
            {
                "id": item.id,
                "color": colors[item.id],
                "bounds": {"x": item.x, "y": item.y, "width": item.width, "height": item.height},
                "pixels": item.pixel_count,
            }
            for item in components
        ],
    }


def write_manifest(manifest: Mapping[str, Any], path: str | Path) -> None:
    """Write a manifest as UTF-8 JSON with a trailing newline."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def read_manifest_file(path: str | Path) -> dict[str, Any]:
    """Read a manifest JSON file without schema validation."""
    source = Path(path)
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ManifestError("cannot read manifest %s: %s" % (source, exc)) from exc
    if not isinstance(data, dict):
        raise ManifestError("manifest must be a JSON object")
    return data


def validate_atlas_structure(manifest: Any, *, require_elements: bool = True) -> dict[str, Any]:
    """Validate the structural fields required to consume an atlas manifest.

    This is intentionally lighter than JSON Schema validation: extraction and
    preview only need a valid atlas header and an elements array. Full schema
    validation remains available through :func:`uatlasgen.core.schema.read_manifest`.
    """
    if not isinstance(manifest, dict) or manifest.get("format") != "uAtlasGen.AtlasManifest":
        raise ManifestError("unsupported or invalid atlas manifest")
    atlas = manifest.get("atlas")
    elements = manifest.get("elements")
    if not isinstance(atlas, dict):
        raise ManifestError("manifest must contain atlas metadata")
    if not isinstance(elements, list):
        raise ManifestError("manifest must contain an elements list")
    if require_elements and not elements:
        raise ManifestError("manifest must contain a non-empty elements list")
    try:
        width, height = int(atlas["width"]), int(atlas["height"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ManifestError("manifest atlas dimensions are invalid") from exc
    if width <= 0 or height <= 0:
        raise ManifestError("manifest atlas dimensions must be positive")
    return manifest


def load_atlas_manifest(path: str | Path, *, require_elements: bool = True) -> dict[str, Any]:
    """Read and structurally validate an atlas manifest file."""
    return validate_atlas_structure(read_manifest_file(path), require_elements=require_elements)
