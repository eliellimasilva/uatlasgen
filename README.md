# uAtlasGen

**Universal Atlas Texture Generator**

uAtlasGen is a command-line tool for analyzing image components, generating texture atlases, and extracting individual elements from atlas images.

The project is being developed around a simple workflow:

1. Identify independent image components and create data describing their regions.
2. Pack multiple images into a new texture atlas.
3. Extract the original elements from an atlas using its manifest.

 > **Development status:** uAtlasGen is under active development. The `create` command is implemented. The `collage` and `crop` commands are currently CLI placeholders and will be implemented in subsequent stages.

## Planned features

- Connected-component detection using image transparency.
- Color-map generation for visualizing detected components.
- JSON manifests containing component IDs, colors, bounds, and pixel counts.
- Texture-atlas composition from multiple input images.
- Configurable atlas packing direction and padding.
- Optional 90-degree element rotation to improve space utilization.
- Manifest-based extraction, including restoration of each element's original orientation.
- PNG and JPEG XL (`.jxl`) input support, including alpha-channel preservation; PNG output.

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

The planned CLI is organized into three subcommands.

### `create`

**Implemented.** Analyze an image and identify connected non-transparent regions. Each detected component receives a unique RGB color in the generated RGBA color map. Original alpha values are preserved within detected regions. The command also writes a JSON component manifest.

Usage (PNG or JPEG XL input):

```bash
uatlasgen create input.png output_colormap.png
```

Optional arguments:

| Option | Description |
| --- | --- |
| `-m, --manifest` | Output manifest path. Defaults to the output image path with a `.json` extension. |
| `--threshold` | Alpha values less than or equal to this value are treated as transparent. Default: `0`. |
| `--connectivity` | Pixel connectivity: `4` or `8`. Default: `8`. |
| `--background` | Optional color-map background in hexadecimal RGB notation (`RRGGBB`). Without it, the background is transparent. |

A component is a group of pixels connected according to the selected connectivity rule. This is transparency-based connected-component detection, not semantic object recognition: touching objects may be detected as one component.

### `collage`

Pack multiple input images into a single texture atlas. Images can be supplied explicitly as file paths or discovered inside a directory.

#### Explicit image paths

Use `-i, --images` to provide one or more input images:

```bash
uatlasgen collage \
    -i leaf_01.png leaf_02.png fruit_01.png \
    -o vegetation_atlas.png
```

#### Directory input

Use `-d, --directory` to collect images from a directory:

```bash
uatlasgen collage \
    -d ./vegetation/ \
    -o vegetation_atlas.png
```

Add `-r, --recursive` to include images from nested subdirectories:

```bash
uatlasgen collage \
    -d ./vegetation/ \
    -r \
    -o vegetation_atlas.png
```

The recursive option is only valid together with `--directory`. It does not apply to explicitly listed files supplied through `--images`. The `--images` and `--directory` input modes are alternatives and should not be used together.

#### Collage options

| Option | Description |
| --- | --- |
| `-i, --images` | One or more input image paths. |
| `-d, --directory` | Directory from which input images are collected. |
| `-r, --recursive` | Search for images in nested directories. Requires `--directory`. |
| `-o, --output-atlas` | Output atlas image path. |
| `-f, --filling-position` | Preferred packing direction. |
| `-p, --padding` | Padding between packed elements. |
| `-a, --allow-rotation` | Allow elements to be rotated by 90 degrees to improve space utilization. |
| `-s, --size` | Atlas dimensions in `WIDTHxHEIGHT` format. |

#### Complete example

```bash
uatlasgen collage \
    -d ./vegetation/ \
    -r \
    -o vegetation_atlas.png \
    -f left-to-right \
    -p 4 \
    -a \
    -s 1024x1024
```

#### Filling position

The following numeric values are reserved for the filling-position modes:

| Value | Name | Direction |
| ---: | --- | --- |
| `0` | `left-to-right` | Left to right |
| `1` | `right-to-left` | Right to left |
| `2` | `top-to-bottom` | Top to bottom |
| `3` | `bottom-to-top` | Bottom to top |

The filling position is a packing preference. The planned packing implementation will use a rectangle bin-packing strategy (such as MaxRects) to search for efficient placements while respecting the selected preference.

The initial rotation policy is restricted to `0°` and `90°`. Rotation is recorded per element in the atlas manifest so that extraction can restore the original orientation.

The exact behavior of `--size` (fixed dimensions versus maximum dimensions and optional trimming) will be finalized as the packing implementation is developed.

### `crop`

Extract individual elements from an atlas using its manifest.

Planned usage:

```bash
uatlasgen crop vegetation_atlas.png \
    --manifest vegetation_atlas.json \
    --output-dir extracted/
```

The extraction process will:

1. Read the atlas manifest.
2. Locate each element using its atlas bounds.
3. Extract the corresponding image region.
4. Apply the inverse of the recorded rotation.
5. Save each element as an individual image.

## Manifest

uAtlasGen uses JSON manifests to describe generated data.

Two manifest roles are planned:

- **Component manifest:** produced by `create`; describes source image dimensions and detected component data.
- **Atlas manifest:** produced by `collage`; describes atlas dimensions, packing settings, and each packed element.

A planned atlas manifest may look like this:

```json
{
  "format": "uatlasgen",
  "version": "1.0",
  "type": "texture-atlas",
  "atlas": {
    "file": "vegetation_atlas.png",
    "width": 1024,
    "height": 1024,
    "padding": 4
  },
  "settings": {
    "filling_position": 0,
    "allow_rotation": true
  },
  "elements": [
    {
      "id": 1,
      "source": "leaf_01.png",
      "bounds": {
        "x": 0,
        "y": 0,
        "width": 128,
        "height": 64
      },
      "rotation": 90
    },
    {
      "id": 2,
      "source": "leaf_02.png",
      "bounds": {
        "x": 132,
        "y": 0,
        "width": 96,
        "height": 96
      },
      "rotation": 0
    }
  ]
}
```

This example is illustrative and describes the planned schema; it is not a guarantee that the current implementation can read or write this exact format.

Bounds are expressed in atlas pixel coordinates. The width and height describe the packed rectangle after rotation. Rotation is stored in degrees, clockwise relative to the source image. Extraction uses this value to restore the source orientation.

## Installation

Clone the repository and install it in editable mode:

```bash
git clone https://github.com/ghxsthmodder/uatlasgen.git
cd uatlasgen
python -m pip install -e .
```

This installs the package metadata, Pillow, JXLPy, and the `uatlasgen` console entry point. The `create` command is ready to use; `collage` and `crop` are still under development.

For dependency-only installation:

```bash
python -m pip install -r requirements.txt
```

JPEG XL decoding is provided by [JXLPy](https://github.com/olokelo/jxlpy), which supplies a Pillow plugin. uAtlasGen registers the plugin when opening a `.jxl` input, so no separate conversion step is required. The `create` command preserves the decoded alpha channel in its generated color map. PNG remains the default output format recommended for interoperability.

JXLPy is distributed under the MIT license. Its Pillow plugin is documented as partially supported and the project is still in alpha, so test it with the JPEG XL files used in your workflow. On Android/Termux, installation may depend on the availability of a compatible package build and the `libjxl` native library.

## Project structure

```text
uatlasgen/
├── pyproject.toml
├── requirements.txt
├── README.md
├── LICENSE
└── src/
    └── uatlasgen/
        ├── __init__.py
        ├── __main__.py
        ├── cli.py
        ├── commands/
        │   └── create.py
        ├── core/
        │   ├── components.py
        │   └── manifest.py
        └── imaging/
            └── colormap.py
```

## Development

Install the development dependencies with `python -m pip install -e ".[dev]"`, then run `python -m pytest`. The suite uses small deterministic PNG fixtures and JPEG XL samples from `samples/texture.ninja/`, covering component separation, 4/8 connectivity, alpha thresholds, output alpha preservation, custom manifests, background colors, and JXL decoding.

The project is being developed incrementally. The current design prioritizes:

- A small, focused command-line interface.
- Explicit, versioned JSON manifests.
- Reversible atlas transformations.
- Preservation of source image transparency.
- A packing workflow that can be extended to additional image formats and use cases.

Contributions, bug reports, and feature suggestions are welcome through the repository's GitHub issue tracker.

## License

See [LICENSE](LICENSE) for license details.
