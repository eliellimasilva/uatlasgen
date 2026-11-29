"""Export atlas manifests to common game-engine metadata formats."""

from __future__ import annotations

import json
from pathlib import Path, PurePath
from typing import Any, Iterable, Mapping

EXPORT_FORMATS = ("texturepacker", "godot", "libgdx", "unity")


def _source_name(source: str) -> str:
    return PurePath(source.replace("\\", "/")).name


def _unique_names(elements: list[dict[str, Any]], keep_extension: bool) -> dict[int, str]:
    names: dict[int, str] = {}
    used: set[str] = set()
    for element in elements:
        filename = _source_name(str(element["source"]))
        path = Path(filename)
        stem, suffix = (path.stem, path.suffix) if keep_extension else (path.stem, "")
        candidate = stem + suffix
        if candidate.casefold() in used:
            candidate = "%s_%d%s" % (stem, int(element["id"]), suffix)
        used.add(candidate.casefold())
        names[int(element["id"])] = candidate
    return names


def _trim_rect(element: dict[str, Any]) -> dict[str, int]:
    trim = element.get("trim")
    if isinstance(trim, dict):
        return {key: int(trim[key]) for key in ("x", "y", "width", "height")}
    source_size = element["source_size"]
    return {"x": 0, "y": 0, "width": int(source_size["width"]), "height": int(source_size["height"])}


def _frame_rect(element: dict[str, Any]) -> dict[str, int]:
    bounds = element["bounds"]
    return {key: int(bounds[key]) for key in ("x", "y", "width", "height")}


def _rotation(element: dict[str, Any]) -> int:
    return int(element.get("rotation", 0))


def _flip(element: dict[str, Any]) -> str:
    return str(element.get("flip", "none"))


def _texturepacker_frame(element: dict[str, Any]) -> dict[str, Any]:
    frame = _frame_rect(element)
    trim = _trim_rect(element)
    source_size = element["source_size"]
    rotation = _rotation(element)
    return {
        "frame": {"x": frame["x"], "y": frame["y"], "w": frame["width"], "h": frame["height"]},
        "rotated": rotation in (90, 270),
        "trimmed": "trim" in element,
        "spriteSourceSize": {"x": trim["x"], "y": trim["y"], "w": trim["width"], "h": trim["height"]},
        "sourceSize": {"w": int(source_size["width"]), "h": int(source_size["height"])},
        "pivot": {"x": 0.5, "y": 0.5},
        "uAtlasGen": {"rotation": rotation, "flip": _flip(element)},
    }


def _texturepacker(manifest: Mapping[str, Any]) -> dict[str, Any]:
    elements = manifest["elements"]
    names = _unique_names(elements, keep_extension=True)
    frames = {names[int(element["id"])]: _texturepacker_frame(element) for element in elements}
    atlas = manifest["atlas"]
    return {
        "frames": frames,
        "meta": {
            "image": atlas["file"],
            "size": {"w": int(atlas["width"]), "h": int(atlas["height"])},
            "scale": "1",
            "format": "RGBA8888",
            "app": "uAtlasGen",
            "version": str(manifest["version"]),
        },
    }


def _godot(manifest: Mapping[str, Any]) -> dict[str, Any]:
    elements = manifest["elements"]
    names = _unique_names(elements, keep_extension=True)
    frames = []
    for element in elements:
        entry = _texturepacker_frame(element)
        frames.append(
            {
                "filename": names[int(element["id"])],
                "frame": entry["frame"],
                "rotated": entry["rotated"],
                "trimmed": entry["trimmed"],
                "spriteSourceSize": entry["spriteSourceSize"],
                "sourceSize": entry["sourceSize"],
                "pivot": entry["pivot"],
                "uAtlasGen": entry["uAtlasGen"],
            }
        )
    atlas = manifest["atlas"]
    return {
        "frames": frames,
        "meta": {
            "image": atlas["file"],
            "size": {"w": int(atlas["width"]), "h": int(atlas["height"])},
            "scale": "1",
            "format": "RGBA8888",
            "app": "uAtlasGen",
            "version": str(manifest["version"]),
        },
    }


def _libgdx(manifest: Mapping[str, Any]) -> str:
    atlas = manifest["atlas"]
    elements = manifest["elements"]
    names = _unique_names(elements, keep_extension=False)
    lines = [
        str(atlas["file"]),
        "size: %d, %d" % (int(atlas["width"]), int(atlas["height"])),
        "format: RGBA8888",
        "filter: Linear, Linear",
        "repeat: none",
    ]
    for element in elements:
        frame = _frame_rect(element)
        trim = _trim_rect(element)
        source_size = element["source_size"]
        rotation = _rotation(element)
        lines.extend(
            [
                names[int(element["id"])],
                "  rotate: %d" % rotation,
                "  xy: %d, %d" % (frame["x"], frame["y"]),
                "  size: %d, %d" % (frame["width"], frame["height"]),
                "  orig: %d, %d" % (int(source_size["width"]), int(source_size["height"])),
                "  offset: %d, %d" % (trim["x"], trim["y"]),
                "  index: -1",
            ]
        )
        if _flip(element) != "none":
            lines.append("  uatlasgen_flip: %s" % _flip(element))
    return "\n".join(lines) + "\n"


def _unity(manifest: Mapping[str, Any]) -> dict[str, Any]:
    atlas = manifest["atlas"]
    elements = manifest["elements"]
    names = _unique_names(elements, keep_extension=True)
    sprites = []
    for element in elements:
        frame = _frame_rect(element)
        trim = _trim_rect(element)
        sprites.append(
            {
                "name": names[int(element["id"])],
                "rect": {"x": frame["x"], "y": frame["y"], "width": frame["width"], "height": frame["height"]},
                "pivot": {"x": 0.5, "y": 0.5},
                "alignment": 0,
                "border": {"left": 0, "bottom": 0, "right": 0, "top": 0},
                "sourceSize": {
                    "width": int(element["source_size"]["width"]),
                    "height": int(element["source_size"]["height"]),
                },
                "trim": trim,
                "rotation": _rotation(element),
                "flip": _flip(element),
            }
        )
    return {
        "texture": atlas["file"],
        "textureSize": {"width": int(atlas["width"]), "height": int(atlas["height"])},
        "pixelsPerUnit": 100,
        "sprites": sprites,
    }


def export_manifest(manifest: Mapping[str, Any], formats: Iterable[str], output_dir: str | Path) -> list[Path]:
    """Write one or more engine metadata files and return their paths."""
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    stem = Path(str(manifest["atlas"]["file"])).stem
    outputs = []
    for format_name in formats:
        if format_name == "texturepacker":
            path = destination / ("%s.texturepacker.json" % stem)
            path.write_text(json.dumps(_texturepacker(manifest), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        elif format_name == "godot":
            path = destination / ("%s.tpsheet" % stem)
            path.write_text(json.dumps(_godot(manifest), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        elif format_name == "libgdx":
            path = destination / ("%s.atlas" % stem)
            path.write_text(_libgdx(manifest), encoding="utf-8")
        elif format_name == "unity":
            path = destination / ("%s.unity.json" % stem)
            path.write_text(json.dumps(_unity(manifest), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        else:
            raise ValueError("unknown export format: %s" % format_name)
        outputs.append(path)
    return outputs
