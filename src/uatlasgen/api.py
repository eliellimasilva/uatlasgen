"""Public Python API for uAtlasGen.

The command-line interface is a thin layer over these functions, so the same
pipeline can be embedded in tools, tests, and game-engine asset pipelines::

    import uatlasgen

    result = uatlasgen.create_atlas("atlas.png", directory="sprites/", trim=True)
    print(result.width, result.height, result.count)
    uatlasgen.export_metadata(result.manifest, ("texturepacker",), "exports/")
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Union, cast

from PIL import Image

from uatlasgen.core.atlas import (
    DIRECTIONS,
    ROTATIONS,
    compose_atlas,
    discover_images,
    parse_size,
)
from uatlasgen.core.atlas import build_atlas as build_atlas_core
from uatlasgen.core.component_atlas import build_atlas_from_components as build_atlas_from_components_core
from uatlasgen.core.components import Component, detect_components
from uatlasgen.core.exporters import EXPORT_FORMATS, export_manifest
from uatlasgen.core.extraction import extract_atlas
from uatlasgen.core.manifest import (
    AtlasManifest,
    ComponentManifest,
    build_component_manifest,
    read_manifest_file,
    write_manifest,
)
from uatlasgen.core.preview import render_preview
from uatlasgen.core.schema import read_manifest, validate_manifest
from uatlasgen.errors import (
    AtlasError,
    ImageLoadError,
    ManifestError,
    ManifestValidationError,
    PackingError,
    UatlasgenError,
)
from uatlasgen.imaging.colormap import create_color_map, parse_background
from uatlasgen.imaging.io import ImagePath, open_image

ImageSource = Union[ImagePath, Image.Image]

__all__ = [
    "AtlasError",
    "AtlasImageResult",
    "AtlasResult",
    "ComponentMapResult",
    "ExportResult",
    "ExtractionResult",
    "ImageLoadError",
    "ManifestError",
    "ManifestValidationError",
    "PackingError",
    "PreviewResult",
    "UatlasgenError",
    "build_atlas",
    "build_atlas_from_components",
    "create_atlas",
    "create_component_map",
    "create_preview",
    "export_metadata",
    "extract_elements",
    "load_manifest",
    "validate_manifest",
]


@dataclass
class ComponentMapResult:
    """Color map, manifest, and detected components from ``create_component_map``."""

    image: Image.Image
    manifest: ComponentManifest
    components: list[Component]
    colors: dict[int, str]
    size: tuple[int, int]

    @property
    def width(self) -> int:
        """Color-map width in pixels."""
        return self.size[0]

    @property
    def height(self) -> int:
        """Color-map height in pixels."""
        return self.size[1]

    def save(self, output_path: ImagePath, manifest_path: Optional[ImagePath] = None) -> tuple[Path, Path]:
        """Write the color map and its manifest, returning both paths."""
        output = Path(output_path)
        destination = Path(manifest_path) if manifest_path is not None else output.with_suffix(".json")
        output.parent.mkdir(parents=True, exist_ok=True)
        self.image.save(output)
        self.manifest["color_map"] = output.name
        write_manifest(self.manifest, destination)
        return output, destination


@dataclass
class AtlasResult:
    """Written atlas and manifest returned by :func:`create_atlas`."""

    atlas_path: Path
    manifest_path: Path
    manifest: AtlasManifest
    width: int
    height: int
    count: int

    def load_image(self) -> Image.Image:
        """Open the generated atlas as an RGBA image."""
        with open_image(self.atlas_path) as opened:
            return opened.convert("RGBA")


@dataclass
class AtlasImageResult:
    """In-memory atlas image and manifest returned by :func:`build_atlas`."""

    image: Image.Image
    manifest: AtlasManifest
    width: int
    height: int
    count: int

    def save(self, output_path: ImagePath, manifest_path: Optional[ImagePath] = None) -> tuple[Path, Path]:
        """Write the atlas PNG and its manifest, returning both paths."""
        output = Path(output_path)
        if output.suffix.lower() != ".png":
            raise ValueError("output atlas must use the .png extension")
        destination = Path(manifest_path) if manifest_path is not None else output.with_suffix(".json")
        output.parent.mkdir(parents=True, exist_ok=True)
        self.image.save(output, format="PNG")
        self.manifest["atlas"]["file"] = output.name
        write_manifest(self.manifest, destination)
        return output, destination


@dataclass
class ExtractionResult:
    """Files written by :func:`extract_elements`."""

    output_dir: Path
    files: list[Path]

    @property
    def count(self) -> int:
        """Number of extracted images."""
        return len(self.files)


@dataclass
class PreviewResult:
    """Preview image written by :func:`create_preview`."""

    output_path: Path


@dataclass
class ExportResult:
    """Metadata files written by :func:`export_metadata`."""

    output_dir: Path
    files: list[Path]

    @property
    def count(self) -> int:
        """Number of exported metadata files."""
        return len(self.files)


COMPONENT_MODES = ("connected", "edge-trim")


def create_component_map(
    source: ImageSource,
    *,
    threshold: int = 0,
    connectivity: int = 8,
    background: Optional[str] = None,
    use_fast: Optional[bool] = None,
    mode: str = "connected",
    edge_trim: int = 1,
    source_name: Optional[str] = None,
    color_map_name: str = "color_map.png",
) -> ComponentMapResult:
    """Detect opaque connected components and build an RGBA color map.

    ``source`` may be an image path or an already-opened PIL image. The returned
    result is not written to disk; call :meth:`ComponentMapResult.save` for that.

    ``mode="edge-trim"`` removes ``edge_trim`` pixels from the border of every
    detected region before it is mapped, so each element's bounds follow its
    trimmed edge coordinates. Thin bridges disappear, which can separate
    elements that connected-component labeling would otherwise merge.
    """
    if not 0 <= threshold <= 255:
        raise ValueError("threshold must be between 0 and 255")
    if connectivity not in (4, 8):
        raise ValueError("connectivity must be 4 or 8")
    if mode not in COMPONENT_MODES:
        raise ValueError("mode must be one of: %s" % ", ".join(COMPONENT_MODES))
    if edge_trim < 0:
        raise ValueError("edge_trim must be zero or greater")
    if mode == "edge-trim" and edge_trim < 1:
        raise ValueError("edge_trim must be at least 1 in edge-trim mode")
    fill = parse_background(background)
    if isinstance(source, Image.Image):
        image = source.convert("RGBA")
        default_name = None
    else:
        with open_image(source) as opened:
            image = opened.convert("RGBA")
            image.load()
        default_name = Path(source).name

    width, height = image.size
    alpha = image.getchannel("A").tobytes()
    trimmed = mode == "edge-trim"
    components = detect_components(
        alpha, width, height, threshold, connectivity, use_fast, trim_edges=edge_trim if trimmed else 0
    )
    color_map, colors = create_color_map(image, components, fill, use_fast)
    manifest = build_component_manifest(
        components,
        width,
        height,
        threshold,
        connectivity,
        background.upper() if background else None,
        source_name or default_name or "image",
        color_map_name,
        colors,
        mode=mode,
        edge_trim=edge_trim if trimmed else 0,
    )
    return ComponentMapResult(color_map, manifest, components, colors, (width, height))


def _normalize_layout_options(
    filling_position: Union[int, str], rotate: Union[int, str], size: Optional[Union[str, tuple[int, int]]]
) -> tuple[int, int, Optional[tuple[int, int]]]:
    if isinstance(filling_position, str):
        try:
            filling_position = DIRECTIONS[filling_position]
        except KeyError as exc:
            raise ValueError("unknown filling position: %s" % filling_position) from exc
    if isinstance(rotate, str):
        try:
            rotate = ROTATIONS[rotate]
        except KeyError as exc:
            raise ValueError("unknown rotation: %s" % rotate) from exc
    if isinstance(size, str):
        size = parse_size(size)
    return filling_position, rotate, size


def build_atlas(
    sources: Iterable[ImageSource],
    *,
    names: Optional[Iterable[str]] = None,
    atlas_name: str = "atlas.png",
    padding: int = 0,
    allow_rotation: bool = False,
    filling_position: Union[int, str] = 0,
    size: Optional[Union[str, tuple[int, int]]] = None,
    extrude: int = 0,
    trim: bool = False,
    trim_threshold: int = 0,
    rotate: Union[int, str] = 0,
    flip: str = "none",
    pot: bool = False,
    jobs: int = 1,
) -> AtlasImageResult:
    """Compose paths and/or Pillow images into an in-memory atlas.

    Nothing is written to disk; call :meth:`AtlasImageResult.save` for that.
    ``names`` supplies manifest names for in-memory images (paths default to
    their basename). ``atlas_name`` is recorded in the manifest until ``save``
    updates it to the real output filename.
    """
    filling_position, rotate, size = _normalize_layout_options(filling_position, rotate, size)
    built = build_atlas_core(
        sources,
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
        jobs=jobs,
    )
    return AtlasImageResult(
        built.image,
        built.manifest,
        built.image.width,
        built.image.height,
        len(built.manifest["elements"]),
    )


def build_atlas_from_components(
    color_map: ImageSource,
    *,
    manifest: Optional[Union[ComponentManifest, Mapping[str, Any], ImagePath]] = None,
    atlas_name: str = "atlas.png",
    padding: int = 0,
    allow_rotation: bool = False,
    filling_position: Union[int, str] = 0,
    size: Optional[Union[str, tuple[int, int]]] = None,
    extrude: int = 0,
    trim: bool = False,
    trim_threshold: int = 0,
    rotate: Union[int, str] = 0,
    flip: str = "none",
    pot: bool = False,
) -> AtlasImageResult:
    """Pack the components of a color map into an in-memory atlas.

    This bridges ``create_component_map`` and ``build_atlas``: every component
    listed in the component manifest is cut out of the color map (using its
    unique color) and packed as ``component_<id>.png``. Pass the ``manifest``
    dictionary returned by ``create_component_map``, or a manifest path; for a
    color-map path the sibling ``.json`` file is used by default. Nothing is
    written until :meth:`AtlasImageResult.save`.
    """
    filling_position, rotate, size = _normalize_layout_options(filling_position, rotate, size)
    built = build_atlas_from_components_core(
        color_map,
        manifest=manifest,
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
    return AtlasImageResult(
        built.image,
        built.manifest,
        built.image.width,
        built.image.height,
        len(built.manifest["elements"]),
    )


def create_atlas(
    output_path: ImagePath,
    images: Optional[Iterable[ImagePath]] = None,
    *,
    directory: Optional[ImagePath] = None,
    recursive: bool = False,
    padding: int = 0,
    allow_rotation: bool = False,
    filling_position: Union[int, str] = 0,
    size: Optional[Union[str, tuple[int, int]]] = None,
    extrude: int = 0,
    trim: bool = False,
    trim_threshold: int = 0,
    rotate: Union[int, str] = 0,
    flip: str = "none",
    pot: bool = False,
    jobs: int = 1,
) -> AtlasResult:
    """Pack images into a PNG atlas and write its JSON manifest.

    Provide either explicit ``images`` or a ``directory`` (optionally
    ``recursive``). ``size`` accepts a ``(width, height)`` tuple or a
    ``"WIDTHxHEIGHT"`` string. ``filling_position`` and ``rotate`` accept the
    same numeric or textual values as the CLI.
    """
    if images is not None and directory is not None:
        raise ValueError("use either images or directory, not both")
    filling_position, rotate, size = _normalize_layout_options(filling_position, rotate, size)

    if directory is not None:
        paths = discover_images(directory=directory, recursive=recursive)
    elif images is not None:
        paths = discover_images(images=list(images))
    else:
        raise ValueError("provide images or a directory")

    output = Path(output_path)
    dimensions, manifest_path, count = compose_atlas(
        paths,
        output,
        padding,
        allow_rotation,
        filling_position,
        size,
        extrude,
        trim,
        trim_threshold,
        rotate,
        flip,
        pot,
        jobs,
    )
    manifest = cast(AtlasManifest, read_manifest_file(manifest_path))
    return AtlasResult(output, Path(manifest_path), manifest, dimensions[0], dimensions[1], count)


def extract_elements(
    atlas_path: ImagePath,
    output_dir: ImagePath = "cropped",
    *,
    manifest_path: Optional[ImagePath] = None,
    restore_size: bool = False,
) -> ExtractionResult:
    """Extract each manifest element into ``output_dir`` as a PNG file."""
    atlas = Path(atlas_path)
    manifest = Path(manifest_path) if manifest_path is not None else atlas.with_suffix(".json")
    files = extract_atlas(atlas, manifest, output_dir, restore_size)
    return ExtractionResult(Path(output_dir), files)


def create_preview(
    atlas_path: ImagePath,
    *,
    manifest_path: Optional[ImagePath] = None,
    output_path: Optional[ImagePath] = None,
    labels: bool = True,
) -> PreviewResult:
    """Render an annotated copy of an atlas with element bounds and labels."""
    atlas = Path(atlas_path)
    manifest = Path(manifest_path) if manifest_path is not None else atlas.with_suffix(".json")
    destination = Path(output_path) if output_path is not None else atlas.with_name(atlas.stem + ".preview.png")
    path = render_preview(atlas, manifest, destination, labels)
    return PreviewResult(path)


def export_metadata(
    manifest: Union[Mapping[str, Any], ImagePath],
    formats: Iterable[str] = EXPORT_FORMATS,
    output_dir: ImagePath = "exports",
) -> ExportResult:
    """Export an atlas manifest to engine metadata formats.

    ``manifest`` may be a validated manifest dictionary or a path to a manifest
    file. Pass ``"all"`` as a format to write every supported exporter.
    """
    data: Mapping[str, Any]
    if isinstance(manifest, (str, Path)):
        data = read_manifest(manifest, "atlas")
    else:
        validate_manifest(manifest, "atlas")
        data = manifest
    requested = [formats] if isinstance(formats, str) else list(formats)
    chosen = list(EXPORT_FORMATS) if "all" in requested else requested
    unknown = [name for name in chosen if name not in EXPORT_FORMATS]
    if unknown:
        raise ValueError("unknown export format(s): %s" % ", ".join(unknown))
    files = export_manifest(data, chosen, output_dir)
    return ExportResult(Path(output_dir), files)


def load_manifest(path: ImagePath, kind: Optional[str] = None) -> Union[AtlasManifest, ComponentManifest]:
    """Read and schema-validate a manifest file."""
    return cast(Union[AtlasManifest, ComponentManifest], read_manifest(path, kind))
