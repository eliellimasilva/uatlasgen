# uAtlasGen

**Universal Atlas Texture Generator**

uAtlasGen is a command-line tool for analyzing image components, generating texture atlases, and extracting individual elements from atlas images.

The project is being developed around a simple workflow:

1. Identify independent image components and create data describing their regions.
2. Pack multiple images into a new texture atlas.
3. Extract the original elements from an atlas using its manifest.

> **Development status:** `create` is implemented. The `collage` command now has input discovery and a standalone MaxRects packing engine; atlas image composition and manifest output are the next stage. `crop` remains a placeholder.

## Features

- Connected-component detection using image transparency.
- Color-map generation and JSON component manifests.
- PNG and JPEG XL (`.jxl`) image input with alpha preservation.
- Deterministic image discovery from explicit paths or directories.
- Recursive directory discovery.
- MaxRects rectangle packing with Best Short Side Fit.
- Optional 90-degree clockwise rotation and per-element padding.
- Four filling-position tie-break preferences.

## Workflow

```text
Input images
    |
    +-- create  --> Color map + component manifest
    |
    +-- collage --> Texture atlas + atlas manifest
                       |
                       +-- crop --> Individual image elements
```

## Command-line interface

### `create`

Analyze an image and identify connected non-transparent regions. Each detected component receives a unique RGB color in the generated RGBA color map. Original alpha values are preserved within detected regions. The command also writes a JSON component manifest.

```bash
uatlasgen create input.png output_colormap.png
```

Optional arguments:

| Option | Description |
| --- | --- |
| `-m, --manifest` | Output manifest path. Defaults to the output image path with a `.json` extension. |
| `--threshold` | Alpha values less than or equal to this value are treated as transparent. Default: `0`. |
| `--connectivity` | Pixel connectivity: `4` or `8`. Default: `8`. |
| `--background` | Optional color-map background in hexadecimal RGB notation (`RRGGBB`). |

This is transparency-based connected-component detection, not semantic object recognition: touching objects may be detected as one component.

### `collage`

The input discovery layer is implemented. It accepts explicit image paths or discovers supported images in a directory. PNG and JPEG XL (`.jxl`) are currently supported.

Explicit files:

```bash
uatlasgen collage -i leaf_01.png leaf_02.png fruit_01.jxl -o atlas.png
```

Directory discovery:

```bash
uatlasgen collage -d ./vegetation/ -o atlas.png
uatlasgen collage -d ./vegetation/ -r -o atlas.png
```

| Option | Description |
| --- | --- |
| `-i, --images` | One or more input image paths. |
| `-d, --directory` | Directory from which input images are collected. |
| `-r, --recursive` | Search nested directories; requires `--directory`. |
| `-o, --output-atlas` | Output atlas image path. |
| `-f, --filling-position` | Packing preference: `0`/`left-to-right`, `1`/`right-to-left`, `2`/`top-to-bottom`, or `3`/`bottom-to-top`. |
| `-p, --padding` | Transparent spacing reserved around each image. Default: `0`. |
| `-a, --allow-rotation` | Allow 90-degree clockwise rotation. |
| `-s, --size` | Reserved for atlas dimension configuration; composition is not implemented yet. |

The two input modes are mutually exclusive. Recursive discovery is only available with `--directory`. Directory results are sorted deterministically by path; explicit paths retain the supplied order. Unsupported file extensions and missing files are rejected.

#### Packing engine

The packing core is independent of Pillow and image decoding. It accepts rectangles and a fixed bin size, returning placements in the caller's original input order.

The current implementation uses the MaxRects algorithm with the Best Short Side Fit heuristic. It supports optional 90-degree rotation, padding on all four sides, and the four filling-position values as tie-break preferences. A packing request fails with a clear `ValueError` if any rectangle cannot fit; it does not silently omit elements.

The packing engine is available as a Python API through `uatlasgen.core.packing.maxrects.pack_rectangles`. Atlas image rendering, automatic atlas sizing, and manifest serialization will be integrated in the next stage.

### `crop`

Extract individual elements from an atlas using its manifest. This command is not implemented yet.

Planned usage:

```bash
uatlasgen crop vegetation_atlas.png --manifest vegetation_atlas.json --output-dir extracted/
```

Extraction will use each element's atlas bounds and reverse its recorded rotation.

## Manifest

Two manifest roles are planned:

- **Component manifest:** produced by `create`; describes source dimensions and detected components.
- **Atlas manifest:** produced by `collage`; will describe atlas dimensions, packing settings, source elements, bounds, and rotation.

The atlas manifest schema and automatic atlas dimension behavior will be finalized alongside atlas composition.

## Installation

```bash
git clone https://github.com/ghxsthmodder/uatlasgen.git
cd uatlasgen
python -m pip install -e ".[dev]"
python -m pytest
```

JPEG XL decoding is provided by [JXLPy](https://github.com/olokelo/jxlpy), which supplies a Pillow plugin. uAtlasGen registers the plugin when opening a `.jxl` input. JXLPy is distributed under the MIT license, and its Pillow plugin is documented as partially supported. On Android/Termux, installation may depend on the availability of a compatible package build and the `libjxl` native library.

## Project structure

```text
uatlasgen/
├── pyproject.toml
├── README.md
├── LICENSE
├── src/uatlasgen/
│   ├── cli.py
│   ├── commands/
│   │   ├── create.py
│   │   └── collage.py
│   ├── core/
│   │   ├── components.py
│   │   ├── manifest.py
│   │   └── packing/
│   │       └── maxrects.py
│   └── imaging/
│       ├── io.py
│       └── colormap.py
└── tests/
```

## License

See [LICENSE](LICENSE) for license details.
