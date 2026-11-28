# uAtlasGen

**Universal Atlas Texture Generator**

uAtlasGen is a command-line tool for analyzing image components, generating texture atlases, and extracting individual elements from atlas images.

## Current status

- `create`: implemented.
- `collage`: input discovery, MaxRects packing, atlas composition, edge extrusion, and JSON manifest generation implemented.
- `crop`: manifest-driven PNG extraction with rotation reversal implemented.
- `preview`: annotated atlas preview with element bounds and labels implemented.

## Workflow

```text
Input images
    |
    +-- create  --> Color map + component manifest
    |
    +-- collage --> Texture atlas + atlas manifest
                       |           |
                       |           +-- preview --> Annotated atlas image
                       |
                       +-- crop --> Individual image elements
```

## Installation

```bash
git clone https://github.com/ghxsthmodder/uatlasgen.git
cd uatlasgen
python -m pip install -e ".[dev]"
python -m pytest
```

JPEG XL decoding is provided by [JXLPy](https://github.com/olokelo/jxlpy), which supplies a Pillow plugin. uAtlasGen registers it when opening a `.jxl` input. JXLPy is distributed under the MIT license, and its Pillow plugin is documented as partially supported. On Android/Termux, installation may depend on a compatible package build and the `libjxl` native library.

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
| `--background` | Optional color-map background in hexadecimal RGB notation (`RRGGBB`). |

This is transparency-based connected-component detection, not semantic object recognition.

## `collage`

Pack PNG and JPEG XL images into a transparent PNG atlas. The command writes a JSON manifest next to the atlas using the same filename with a `.json` extension.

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
| `-a, --allow-rotation` | Allow 90-degree clockwise rotation. |
| `-s, --size` | Maximum atlas dimensions in `WIDTHxHEIGHT` format. |

The two input modes are mutually exclusive. Recursive discovery is only available with `--directory`. Directory results are sorted deterministically; explicit paths retain their supplied order.

When `--size` is omitted, the packer searches power-of-two bin dimensions and selects the smallest-area candidate it can pack into. When `--size` is supplied, those dimensions are maximum limits. In both cases, the resulting PNG is trimmed to the occupied bounds, including the requested outer padding. Consequently, the final atlas dimensions can be smaller and need not be powers of two.

Edge extrusion replicates the outermost pixel rows, columns, and corners into reserved padding to reduce texture bleeding during filtering and mipmapping. Set `--padding` to at least the desired `--extrude` amount. Extrusion is disabled by default.\n\nThe packing core uses the MaxRects algorithm with the Best Short Side Fit heuristic. It is independent of Pillow and supports optional 90-degree rotation, padding on all four sides, and filling-position tie-break preferences. If the supplied maximum dimensions cannot fit every image, the command fails rather than dropping any input.

### Atlas manifest

The JSON manifest contains the atlas filename and dimensions, padding, packing settings, and an element entry for each source image. Each element records its source filename, original dimensions (`source_size`), atlas bounds, normalized UV rectangle (`uv`), and clockwise rotation in degrees. Bounds describe the packed image rectangle after rotation and exclude padding. The UV values are derived from the final atlas dimensions.

Example:

```json
{
  "format": "uAtlasGen.AtlasManifest",
  "version": "1.1",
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
    "auto_size": false
  },
  "elements": [
    {
      "id": 1,
      "source": "leaf_01.png",
      "source_size": {"width": 128, "height": 64},
      "bounds": {"x": 2, "y": 2, "width": 128, "height": 64},
      "uv": {"x": 0.00390625, "y": 0.0078125, "width": 0.25, "height": 0.25},
      "rotation": 0
    }
  ]
}
```

## `crop`

Extract each element using its manifest bounds and reverse any recorded clockwise 90-degree rotation. Outputs are PNG files named after each source image; manifest paths are reduced to their basename for safety.

```bash
uatlasgen crop vegetation_atlas.png --manifest vegetation_atlas.json --output-dir extracted/
```

The manifest defaults to the atlas filename with a `.json` extension, and the output directory defaults to `cropped/`.\n\n## `preview`\n\nRender an annotated copy of an atlas. Each element receives a colored rectangle and, by default, a label containing its index and source filename.\n\n```bash\nuatlasgen preview vegetation_atlas.png\nuatlasgen preview vegetation_atlas.png --output debug/vegetation_preview.png\nuatlasgen preview vegetation_atlas.png --no-labels\n```\n\n| Option | Description |\n| --- | --- |\n| `-m, --manifest` | Atlas manifest; defaults to the atlas path with `.json`. |\n| `-o, --output` | Output PNG path; defaults to `<atlas>.preview.png`. |\n| `--no-labels` | Draw bounds without text labels. |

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
