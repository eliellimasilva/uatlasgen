"""JSON manifest serialization."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from uatlasgen.core.components import Component


def build_component_manifest(
    components: list[Component],
    width: int,
    height: int,
    threshold: int,
    connectivity: int,
    background: str | None,
    source_name: str,
    color_map_name: str,
    colors: dict[int, str],
) -> dict[str, Any]:
    """Build the stable, JSON-serializable component manifest structure."""
    return {
        "format": "uAtlasGen.ComponentManifest",
        "version": "1.0",
        "source": source_name,
        "color_map": color_map_name,
        "image": {"width": width, "height": height},
        "settings": {
            "threshold": threshold,
            "connectivity": connectivity,
            "background": background,
        },
        "components": [
            {
                "id": component.id,
                "color": colors[component.id],
                "bounds": {
                    "x": component.x,
                    "y": component.y,
                    "width": component.width,
                    "height": component.height,
                },
                "pixels": component.pixel_count,
            }
            for component in components
        ],
    }


def write_manifest(manifest: dict[str, Any], path: str | Path) -> None:
    """Write a manifest as UTF-8 JSON with a trailing newline."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
