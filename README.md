# uAtlasGen

**Universal Atlas Texture Generator**

uAtlasGen is a command-line tool for analyzing image components, generating texture atlases, extracting individual elements from atlas images, and exporting metadata for game engines.

## Current status

- `create`: implemented, with optional NumPy/SciPy acceleration.
- `collage`: input discovery, MaxRects packing, trimming, transforms, edge extrusion, power-of-two output, and JSON manifest generation implemented.
- `atlas-from-components`: packs every component of a `create` color map into an atlas without an intermediate directory of images.
- `--json` on every file-producing command for scripts and CI.
- `crop`: manifest-driven PNG extraction with rotation/flip reversal and optional size restoration implemented.
- `preview`: annotated atlas preview with element bounds and labels implemented.
- `export`: TexturePacker, Godot, libGDX, and Unity metadata exporters implemented.
- `validate`: JSON Schema validation for atlas and component manifests implemented.
- Public Python API (`uatlasgen.create_atlas`, `create_component_map`, `extract_elements`, `create_preview`, `export_metadata`, `load_manifest`) with typed result objects.
- Native Rust implementation in [`native/`](native/README.md): a standalone `uatlasgen` binary with `collage`, currently covering Linux x64, Windows x64, and an Android arm64 (Termux) build. It writes manifests that are byte-identical to the Python ones and needs no C image libraries.

## Workflow

```text
Input images
    |
    +-- create  --> Color map + component manifest
    |                  |
    |                  +-- atlas-from-components --> Texture atlas directly
    |
    +-- collage --> Texture atlas + atlas manifest
                       |           |
                       |           +-- preview  --> Annotated atlas image
                       |           +-- crop     --> Individual image elements
                       |           +-- export   --> Engine metadata
                       |
                       +-- validate --> Schema validation
```

## Installation

Base installation includes Pillow and JSON Schema validation, but not JPEG XL decoding:

```bash
python -m pip install uatlasgen
```

Development installation:

```bash
git clone https://github.com/eliellimasilva/uatlasgen.git
cd uatlasgen
python -m pip install -e ".[dev]"
python -m pytest
```

### Optional extras

| Extra | Purpose |
| --- | --- |
| `jxl` | JPEG XL decoding with MIT-licensed [JXLPy](https://github.com/olokelo/jxlpy). Requires `libjxl` development headers at build time and does not compile on Python 3.13+ against current `libjxl`; prefer `jxl-gpl` on those versions. |
| `jxl-gpl` | Prebuilt JPEG XL wheels via [pillow-jxl-plugin](https://github.com/Isotr0py/pillow-jpegxl-plugin), licensed GPL-3.0-or-later. |
| `fast` | NumPy/SciPy acceleration for `create` component labeling. |
| `all` | `jxl` plus `fast`; does not include the GPL fallback. |

```bash
python -m pip install "uatlasgen[jxl]"
python -m pip install "uatlasgen[jxl-gpl]"
python -m pip install "uatlasgen[fast]"
```

uAtlasGen registers the first available JPEG XL Pillow plugin when opening a `.jxl` input. JXLPy is preferred because it is MIT-licensed. The GPL fallback is useful when a compiler or `libjxl-dev` is unavailable. On Android/Termux, installation may depend on a compatible package build and the `libjxl` native library.

Supported input formats are PNG, JPEG, JPEG XL, WebP, TGA, BMP, TIFF, and GIF.

## Python library

The command-line interface is a thin layer over a public Python API, so the same pipeline can be embedded in tools, tests, and asset pipelines. The API exposes typed result objects instead of relying on `argparse` namespaces.

```python
import uatlasgen

# Connected components and an in-memory RGBA color map.
components = uatlasgen.create_component_map("foliage.png", threshold=8, background="#202020")
components.save("foliage_colormap.png")
print(len(components.components), components.width, components.height)

# Build an atlas from a directory (or pass explicit image paths).
atlas = uatlasgen.create_atlas(
    "vegetation_atlas.png",
    directory="vegetation/",
    recursive=True,
    padding=2,
    trim=True,
    pot=True,
)
print(atlas.width, atlas.height, atlas.count)
print(atlas.manifest["elements"][0]["uv"])

# Extract elements, render a preview, export metadata, and validate.
uatlasgen.extract_elements(atlas.atlas_path, "cropped/", restore_size=True)
uatlasgen.create_preview(atlas.atlas_path, labels=False)
uatlasgen.export_metadata(atlas.manifest, ("texturepacker", "godot"), "exports/")
uatlasgen.load_manifest(atlas.manifest_path)
```

| Function | Result | Description |
| --- | --- | --- |
| `create_component_map` | `ComponentMapResult` | Detect components and build a color map; call `.save()` to write the image and manifest. |
| `create_atlas` | `AtlasResult` | Pack images or a directory into an atlas; exposes `width`, `height`, `count`, `manifest`, and `load_image()`. |
| `build_atlas` | `AtlasImageResult` | Compose paths and/or Pillow images entirely in memory; call `.save()` to write the PNG and manifest. |
| `build_atlas_from_components` | `AtlasImageResult` | Pack every component of a color map into an in-memory atlas using its component manifest. |
| `extract_elements` | `ExtractionResult` | Extract manifest elements as PNG files; exposes `files` and `count`. |
| `create_preview` | `PreviewResult` | Render an annotated preview; exposes `output_path`. |
| `export_metadata` | `ExportResult` | Export a manifest dict or path to engine metadata; accepts `"all"`. |
| `load_manifest` | `dict` | Read and schema-validate a manifest file. |
| `validate_manifest` | `str` | Validate an in-memory manifest and return its detected kind. |

Library errors derive from `uatlasgen.UatlasgenError`. `ManifestError`, `ManifestValidationError`, `PackingError`, and `AtlasError` still subclass `ValueError`, and `ImageLoadError` still subclasses `OSError`, so existing handlers keep working while new code can catch specific failures.

### Common asset-pipeline recipes

#### Build one atlas per folder and export for every engine

```python
from pathlib import Path

import uatlasgen

raw = Path("assets/raw")
build = Path("assets/build")

for group in sorted(path for path in raw.iterdir() if path.is_dir()):
    atlas = uatlasgen.create_atlas(
        build / f"{group.name}.png",
        directory=group,
        recursive=True,
        padding=2,
        extrude=2,
        trim=True,
        pot=True,
        jobs=0,
    )
    uatlasgen.export_metadata(atlas.manifest, ("all",), build / "exports" / group.name)
    print(f"{group.name}: {atlas.count} sprites in {atlas.width}x{atlas.height}")
```

`jobs=0` uses all available CPU cores while decoding source images.

#### Validate every uAtlasGen manifest in CI

```python
import json
from pathlib import Path

import uatlasgen

formats = {"uAtlasGen.AtlasManifest", "uAtlasGen.ComponentManifest"}
invalid = []

for path in sorted(Path("assets/build").rglob("*.json")):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        invalid.append(f"{path}: {exc}")
        continue
    if data.get("format") not in formats:
        continue  # Skip TexturePacker, Unity, and other engine exports.
    try:
        uatlasgen.validate_manifest(data)
    except uatlasgen.ManifestValidationError as exc:
        invalid.append(f"{path}: {exc}")

if invalid:
    raise SystemExit("Invalid manifests:\n" + "\n".join(invalid))
```

#### Analyze generated or in-memory images

```python
from PIL import Image, ImageDraw

import uatlasgen

canvas = Image.new("RGBA", (256, 128), (0, 0, 0, 0))
draw = ImageDraw.Draw(canvas)
draw.ellipse((8, 8, 72, 72), fill=(220, 40, 40, 255))
draw.rectangle((120, 24, 232, 104), fill=(40, 120, 220, 255))

result = uatlasgen.create_component_map(canvas, threshold=0, connectivity=8)
for component in result.components:
    print(component.id, result.colors[component.id], component.x, component.y, component.pixel_count)
```

`create_component_map` accepts a path or a Pillow image; nothing is written until `result.save(...)` is called.

#### Compose in-memory images without touching disk

```python
from PIL import Image

import uatlasgen

sprites = [
    Image.new("RGBA", (32, 32), (220, 40, 40, 255)),
    Image.new("RGBA", (16, 48), (40, 120, 220, 255)),
]
atlas = uatlasgen.build_atlas(sprites, names=["hero.png", "cursor.png"], padding=2, trim=True)
print(atlas.width, atlas.height, atlas.count)
print(atlas.manifest["elements"][0]["uv"])
atlas.save("build/in_memory_atlas.png")
```

`names` is only required for in-memory images whose manifest names matter; it defaults to `image_1.png`, `image_2.png`, and so on. Paths keep their basename. `create_atlas` remains the convenient file-based entry point.

#### Turn detected components into a texture atlas

`build_atlas_from_components` closes the gap between `create` and `collage`: each component listed in the component manifest is cut out of the color map by its unique color and packed as `component_<id>.png`.

```python
import uatlasgen

components = uatlasgen.create_component_map("sprites.png", mode="edge-trim", edge_trim=1)
atlas = uatlasgen.build_atlas_from_components(components.image, manifest=components.manifest, padding=2)
print(atlas.count, atlas.width, atlas.height)
atlas.save("build/component_atlas.png")
```

Pass a color-map path instead of an image to read the sibling `.json` component manifest automatically. Matching pixels keep their source alpha, while pixels inside a component's bounds that use another color are cleared. Packing options (`padding`, `allow_rotation`, `size`, `pot`, and the rest of `build_atlas`) are forwarded unchanged.

#### Repack selected sprites and read atlas UVs

```python
import uatlasgen

atlas = uatlasgen.create_atlas(
    "build/hero_atlas.png",
    ["raw/hero_idle.png", "raw/hero_run.png", "raw/hero_jump.png"],
    allow_rotation=True,
    filling_position="top-to-bottom",
    padding=1,
    trim=True,
)

for element in atlas.manifest["elements"]:
    uv = element["uv"]
    print(element["source"], uv["x"], uv["y"], uv["width"], uv["height"], element["rotation"])
```

## `create`

Analyze an image and identify connected non-transparent regions. Each detected component receives a unique RGB color in the generated RGBA color map. Original alpha values are preserved within detected regions. The command also writes a JSON component manifest.

```bash
uatlasgen create input.png output_colormap.png
```

Options:

| Option | Description |
| --- | --- |
| `-m, --manifest` | Output manifest path. Defaults to the output image path with a `.json` extension. |
| `--threshold` | Alpha values less than or equal to this value are treated as transparent. Default: `0`. |
| `--connectivity` | Pixel connectivity: `4` or `8`. Default: `8`. |
| `--mode` | Element identification mode: `connected` or `edge-trim`. Default: `connected`. |
| `--edge-trim` | Border pixels removed from every element in `edge-trim` mode. Default: `1`. |
| `--background` | Optional color-map background in hexadecimal RGB notation (`RRGGBB`). |
| `--no-fast` | Disable the optional NumPy/SciPy labeling path. |

This is transparency-based connected-component detection, not semantic object recognition.

`edge-trim` keeps that detection but erodes each region by `--edge-trim` pixels before it is mapped, so every element's bounds and pixel count follow its trimmed edge coordinates. The image border counts as background. Thin bridges disappear, which separates elements that connected-component labeling would otherwise merge, and regions smaller than the trim amount vanish:

```bash
uatlasgen create sprites.png edge_trim_map.png --mode edge-trim --edge-trim 1
```

The same mode is available from Python as `create_component_map(..., mode="edge-trim", edge_trim=1)`. The component manifest records `settings.mode` and `settings.edge_trim` so trimming is reproducible.

## `collage`

Pack PNG, JPEG, JPEG XL, WebP, TGA, BMP, TIFF, and GIF images into a transparent PNG atlas. The command writes a JSON manifest next to the atlas using the same filename with a `.json` extension.

Explicit paths:

```bash
uatlasgen collage -i leaf_01.png leaf_02.png fruit_01.jxl -o vegetation_atlas.png
```

Directory discovery:

```bash
uatlasgen collage -d ./vegetation/ -o vegetation_atlas.png
uatlasgen collage -d ./vegetation/ -r -o vegetation_atlas.png
```

| Option | Description |
| --- | --- |
| `-i, --images` | One or more input image paths. |
| `-d, --directory` | Directory from which input images are collected. |
| `-r, --recursive` | Search nested directories; requires `--directory`. |
| `-o, --output-atlas` | Output atlas PNG path. |
| `-f, --filling-position` | `0`/`left-to-right`, `1`/`right-to-left`, `2`/`top-to-bottom`, or `3`/`bottom-to-top`. |
| `-p, --padding` | Spacing reserved around every image. Default: `0`. |
| `-e, --extrude` | Replicate edge pixels into reserved padding; cannot exceed `--padding`. Default: `0`. |
| `-a, --allow-rotation` | Allow automatic 90-degree clockwise rotation while packing. |
| `--rotate` | Force a clockwise rotation before packing: `0`, `90`, `180`, or `270`. Default: `0`. |
| `--flip` | Flip images before packing: `none`, `horizontal`, `vertical`, or `both`. Default: `none`. |
| `-t, --trim` | Trim transparent borders from each input image before packing. |
| `--trim-threshold` | Alpha values less than or equal to this value are trimmed. Default: `0`. |
| `--pot` | Round the output atlas dimensions up to powers of two. |
| `-s, --size` | Maximum atlas dimensions in `WIDTHxHEIGHT` format. |
| `-j, --jobs` | Parallel image decoding workers; `0` uses the CPU count. Default: `1`. |

The two input modes are mutually exclusive. Recursive discovery is only available with `--directory`. Directory results are sorted deterministically; explicit paths retain their supplied order.

When `--size` is omitted, the packer searches power-of-two bin dimensions and selects the smallest-area candidate it can pack into. When `--size` is supplied, those dimensions are maximum limits. In both cases, the resulting PNG is trimmed to the occupied bounds, including the requested outer padding, unless `--pot` is used. Consequently, the final atlas dimensions can be smaller and need not be powers of two unless `--pot` is requested.

Edge extrusion replicates the outermost pixel rows, columns, and corners into reserved padding to reduce texture bleeding during filtering and mipmapping. Set `--padding` to at least the desired `--extrude` amount. Extrusion is disabled by default.

Trimming removes fully transparent borders before transforms and packing. The manifest records the opaque region in source coordinates so `crop --restore-size` can rebuild the original canvas. Removed border pixels are not stored; restored borders are transparent with zero RGB. Trimming is disabled by default.

Forced transforms are applied in this order: trim, flip, forced rotation, then optional automatic 90-degree packing rotation. `crop` reverses them in the opposite order. `--pot` rounds the occupied output dimensions up to powers of two and fails if the rounded size exceeds the supplied `--size`.

The packing core uses the MaxRects algorithm with the Best Short Side Fit heuristic. It is independent of Pillow and supports optional 90-degree rotation, padding on all four sides, and filling-position tie-break preferences. If the supplied maximum dimensions cannot fit every image, the command fails rather than dropping any input.

### Atlas manifest

The JSON manifest contains the atlas filename and dimensions, padding, packing settings, trim/transform settings, and an element entry for each source image. Each element records its source filename, original dimensions (`source_size`), atlas bounds, normalized UV rectangle (`uv`), clockwise rotation in degrees, flip mode, and optional trim rectangle. Bounds describe the packed image rectangle after trim, transform, and rotation, and exclude padding. The UV values are derived from the final atlas dimensions.

Example:

```json
{
  "format": "uAtlasGen.AtlasManifest",
  "version": "1.2",
  "type": "texture-atlas",
  "atlas": {
    "file": "vegetation_atlas.png",
    "width": 512,
    "height": 256,
    "padding": 2,
    "extrude": 0
  },
  "settings": {
    "filling_position": 0,
    "allow_rotation": true,
    "max_size": {"width": 1024, "height": 1024},
    "auto_size": false,
    "trim": true,
    "trim_threshold": 0,
    "rotate": 0,
    "flip": "none",
    "pot": false
  },
  "elements": [
    {
      "id": 1,
      "source": "leaf_01.png",
      "source_size": {"width": 128, "height": 64},
      "bounds": {"x": 2, "y": 2, "width": 120, "height": 60},
      "uv": {"x": 0.00390625, "y": 0.0078125, "width": 0.234375, "height": 0.234375},
      "rotation": 0,
      "flip": "none",
      "trim": {"x": 4, "y": 2, "width": 120, "height": 60}
    }
  ]
}
```

## `atlas-from-components`

Pack the components of a color map into a texture atlas, skipping the intermediate directory of cropped images. Each component is cut out by its unique color and named `component_<id>.png` in the atlas manifest.

```bash
uatlasgen create sprites.png sprites_map.png
uatlasgen atlas-from-components sprites_map.png -o sprites_atlas.png
```

The component manifest defaults to the color-map path with a `.json` extension. Every packing option from `collage` is accepted except `--jobs`, and the output manifest is written next to the atlas.

| Option | Description |
| --- | --- |
| `-m, --manifest` | Component manifest; defaults to the color map path with `.json`. |
| `-o, --output-atlas` | Output atlas PNG path. |

Matching pixels keep their source alpha, while pixels inside a component's bounds that use another color are cleared. When the manifest records a background color, a component that shares it is rejected: its pixels would be indistinguishable from the background pixels filling the gaps inside its bounds. Color maps built by current `create` versions never assign the background color to a component.

## `crop`

Extract each element using its manifest bounds and reverse recorded rotation and flip transforms. Outputs are PNG files named after each source image; manifest paths are reduced to their basename for safety.

```bash
uatlasgen crop vegetation_atlas.png --manifest vegetation_atlas.json --output-dir extracted/
uatlasgen crop vegetation_atlas.png --restore-size
```

The manifest defaults to the atlas filename with a `.json` extension, and the output directory defaults to `cropped/`.

| Option | Description |
| --- | --- |
| `-m, --manifest` | Atlas manifest; defaults to the atlas path with `.json`. |
| `-o, --output-dir` | Directory for extracted PNG files. Default: `cropped`. |
| `--restore-size` | Rebuild each original `source_size` canvas for trimmed elements. |

## `preview`

Render an annotated copy of an atlas. Each element receives a colored rectangle and, by default, a label containing its index and source filename.

```bash
uatlasgen preview vegetation_atlas.png
uatlasgen preview vegetation_atlas.png --output debug/vegetation_preview.png
uatlasgen preview vegetation_atlas.png --no-labels
```

| Option | Description |
| --- | --- |
| `-m, --manifest` | Atlas manifest; defaults to the atlas path with `.json`. |
| `-o, --output` | Output PNG path; defaults to `<atlas>.preview.png`. |
| `--no-labels` | Draw bounds without text labels. |

## `export`

Export an existing atlas manifest to common engine metadata formats.

```bash
uatlasgen export vegetation_atlas.json --format all --output-dir exports/
uatlasgen export vegetation_atlas.json --format texturepacker libgdx
```

| Format | Output | Notes |
| --- | --- | --- |
| `texturepacker` | `<atlas>.texturepacker.json` | TexturePacker JSON Hash format. |
| `godot` | `<atlas>.tpsheet` | Godot TexturePacker sheet JSON. |
| `libgdx` | `<atlas>.atlas` | libGDX text atlas. |
| `unity` | `<atlas>.unity.json` | Portable Unity sprite metadata JSON. |

The exporters preserve `rotation` and `flip` in uAtlasGen-specific fields. TexturePacker and Godot consumers only standardize 90-degree rotation; 180/270-degree rotations and flips may require custom handling. The Unity exporter writes portable JSON rather than a version-specific `.meta` file.

## `validate`

Validate one or more manifests against the bundled JSON Schemas.

```bash
uatlasgen validate vegetation_atlas.json component_map.json
uatlasgen validate --kind atlas vegetation_atlas.json
uatlasgen validate --json vegetation_atlas.json component_map.json
```

All supplied manifests are checked before the command exits. Each failure is reported, and the command exits with status `1` if any manifest is invalid.

## Machine-readable output

Every file-producing command (`create`, `collage`, `atlas-from-components`, `crop`, `preview`, `export`, and `validate`) accepts `--json`. The command then prints a single JSON object on stdout instead of its text summary:

```json
{"command": "create", "ok": true, "components": 12, "width": 320, "height": 240, "color_map": "map.png", "manifest": "map.json"}
```

Failures keep the same envelope with `"ok": false` and an `"error"` message, and exit with status `1`:

```json
{"command": "create", "ok": false, "error": "cannot open input image 'missing.png': ..."}
```

`validate` adds per-file details under `"results"`, and `export` lists the written files under `"files"`. Without `--json`, the commands print their usual text summary and invalid usage still exits with status `2`.

Schemas are versioned and installed inside the package:

- `atlas-manifest-1.2.schema.json`
- `component-manifest-1.0.schema.json`

## Performance

The `create` command automatically uses SciPy's connected-component labeling when NumPy and SciPy are installed. Install the `fast` extra and run the benchmark:

```bash
python -m pip install "uatlasgen[fast]"
python benchmarks/benchmark_components.py --width 1024 --height 1024
python benchmarks/benchmark_create.py --width 1024 --height 1024
python benchmarks/benchmark_atlas.py --count 128 --size 64
```

`benchmark_create.py` measures the full component-detection plus color-map pipeline, and `benchmark_atlas.py` measures in-memory atlas composition. Both report Python-traced peak memory; Pillow's native image buffers are not included in that number. See [`benchmarks/README.md`](benchmarks/README.md) for a reproducible baseline and caveats.

Use `create --no-fast` to force the pure-Python implementation. `collage --jobs N` decodes and preprocesses source images in parallel while preserving input order.

## Project structure

```text
uatlasgen/
├── pyproject.toml
├── README.md
├── CHANGELOG.md
├── LICENSE
├── benchmarks/
│   ├── README.md
│   ├── benchmark_atlas.py
│   ├── benchmark_components.py
│   └── benchmark_create.py
├── src/uatlasgen/
│   ├── cli.py
│   ├── commands/
│   │   ├── collage.py
│   │   ├── create.py
│   │   ├── crop.py
│   │   ├── export.py
│   │   ├── preview.py
│   │   └── validate.py
│   ├── api.py
│   ├── errors.py
│   ├── core/
│   │   ├── atlas.py
│   │   ├── components.py
│   │   ├── exporters.py
│   │   ├── extraction.py
│   │   ├── manifest.py
│   │   ├── preview.py
│   │   ├── schema.py
│   │   └── packing/
│   │       └── maxrects.py
│   ├── imaging/
│   │   ├── colormap.py
│   │   └── io.py
│   └── schemas/
│       ├── atlas-manifest-1.2.schema.json
│       └── component-manifest-1.0.schema.json
└── tests/
```

## Development

```bash
python -m pip install -e ".[dev,jxl,fast]"
ruff check src tests benchmarks
ruff format --check src tests benchmarks
mypy src
python -m pytest --cov=uatlasgen --cov-report=term-missing
```

Releases are built from tags matching `v*`. The release workflow first runs lint, type checking, and the full test suite, then verifies that the tag matches the package version before building. It validates distributions with `twine`, creates a GitHub release, and publishes to PyPI through trusted publishing. Configure the `pypi` environment in the repository settings before tagging.

## License

See [LICENSE](LICENSE) for license details. The base package is MIT-licensed. Optional dependencies keep their own licenses; the `jxl-gpl` extra installs a GPL-3.0-or-later decoder.
