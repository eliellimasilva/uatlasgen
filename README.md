# uAtlasGen

**Universal Atlas Texture Generator**

uAtlasGen is a command-line tool for analyzing image components, generating
texture atlases, extracting individual elements from atlas images, and exporting
metadata for game engines.

It is written in Rust and ships as a single static binary. The whole stack is
pure Rust: image decoding uses the [`image`](https://crates.io/crates/image)
crate, and JPEG XL decoding uses
[`jxl-oxide`](https://github.com/tirr-c/jxl-oxide), so there are no C image
libraries to install and cross-compilation needs no codec SDK.

## Installation

Download the archive for your platform from the
[releases](https://github.com/eliellimasilva/uatlasgen/releases) page, unpack it,
and put `uatlasgen` somewhere on your `PATH`.

| Platform | Archive |
| --- | --- |
| Linux x64 | `uatlasgen-<version>-x86_64-unknown-linux-gnu.tar.gz` |
| Windows x64 | `uatlasgen-<version>-x86_64-pc-windows-msvc.zip` |
| Android arm64 (Termux) | `uatlasgen-<version>-aarch64-linux-android.tar.gz` |

On Termux, unpack the Android archive and run the binary directly; it only needs
the bionic libc that Termux already provides:

```bash
tar -xzf uatlasgen-*-aarch64-linux-android.tar.gz
install -m 755 uatlasgen-*-aarch64-linux-android/uatlasgen "$PREFIX/bin/"
uatlasgen --version
```

Building from source requires Rust 1.85 or newer:

```bash
git clone https://github.com/eliellimasilva/uatlasgen.git
cd uatlasgen
cargo build --release      # target/release/uatlasgen
cargo install --path crates/cli
```

Supported input formats are PNG, JPEG, JPEG XL, WebP, TGA, BMP, TIFF, and GIF.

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

## `create`

Analyze an image and identify connected non-transparent regions. Each detected
component receives a unique RGB color in the generated RGBA color map. Original
alpha values are preserved within detected regions. The command also writes a
JSON component manifest.

```bash
uatlasgen create input.png output_colormap.png
```

| Option | Description |
| --- | --- |
| `-m, --manifest` | Output manifest path. Defaults to the output image path with a `.json` extension. |
| `--threshold` | Alpha values less than or equal to this value are treated as transparent. Default: `0`. |
| `--connectivity` | Pixel connectivity: `4` or `8`. Default: `8`. |
| `--mode` | Element identification mode: `connected` or `edge-trim`. Default: `connected`. |
| `--edge-trim` | Border pixels removed from every element in `edge-trim` mode. Default: `1`. |
| `--background` | Optional color-map background in hexadecimal RGB notation (`RRGGBB`). |
| `--no-fast` | Accepted for compatibility; this build is always fast. |
| `--json` | Print a machine-readable report instead of the text summary. |

This is transparency-based connected-component detection, not semantic object
recognition.

`edge-trim` keeps that detection but erodes each region by `--edge-trim` pixels
before it is mapped, so every element's bounds and pixel count follow its
trimmed edge coordinates. The image border counts as background. Thin bridges
disappear, which separates elements that connected-component labeling would
otherwise merge, and regions smaller than the trim amount vanish:

```bash
uatlasgen create sprites.png edge_trim_map.png --mode edge-trim --edge-trim 1
```

The component manifest records `settings.mode` and `settings.edge_trim` so
trimming is reproducible.

## `collage`

Pack images into a transparent PNG atlas. The command writes a JSON manifest next
to the atlas using the same filename with a `.json` extension.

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
| `--preserve-names` | Record input paths (relative to the input directory for `-d`) in the manifest `source` field instead of reducing them to basenames. |

The two input modes are mutually exclusive. Recursive discovery is only
available with `--directory`. Directory results are sorted deterministically;
explicit paths retain their supplied order.

When `--size` is omitted, the packer searches power-of-two bin dimensions and
selects the smallest-area candidate it can pack into. When `--size` is supplied,
those dimensions are maximum limits. In both cases, the resulting PNG is trimmed
to the occupied bounds, including the requested outer padding, unless `--pot` is
used. Consequently, the final atlas dimensions can be smaller and need not be
powers of two unless `--pot` is requested.

Edge extrusion replicates the outermost pixel rows, columns, and corners into
reserved padding to reduce texture bleeding during filtering and mipmapping. Set
`--padding` to at least the desired `--extrude` amount. Extrusion is disabled by
default.

Trimming removes fully transparent borders before transforms and packing. The
manifest records the opaque region in source coordinates so `crop --restore-size`
can rebuild the original canvas. Removed border pixels are not stored; restored
borders are transparent with zero RGB. Trimming is disabled by default.

Forced transforms are applied in this order: trim, flip, forced rotation, then
optional automatic 90-degree packing rotation. `crop` reverses them in the
opposite order. `--pot` rounds the occupied output dimensions up to powers of two
and fails if the rounded size exceeds the supplied `--size`.

The packing core uses the MaxRects algorithm with the Best Short Side Fit
heuristic, with optional 90-degree rotation, padding on all four sides, and
filling-position tie-break preferences. If the supplied maximum dimensions
cannot fit every image, the command fails rather than dropping any input.

### Atlas manifest

The JSON manifest contains the atlas filename and dimensions, padding, packing
settings, trim/transform settings, and an element entry for each source image.
Each element records its source filename, original dimensions (`source_size`),
atlas bounds, normalized UV rectangle (`uv`), clockwise rotation in degrees, flip
mode, and optional trim rectangle. Bounds describe the packed image rectangle
after trim, transform, and rotation, and exclude padding. The UV values are
derived from the final atlas dimensions.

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

Pack the components of a color map into a texture atlas, skipping the
intermediate directory of cropped images. Each component is cut out by its unique
color and named `component_<id>.png` in the atlas manifest.

```bash
uatlasgen create sprites.png sprites_map.png
uatlasgen atlas-from-components sprites_map.png -o sprites_atlas.png
```

The component manifest defaults to the color-map path with a `.json` extension.
Every packing option from `collage` is accepted except `--jobs`, and the output
manifest is written next to the atlas.

| Option | Description |
| --- | --- |
| `-m, --manifest` | Component manifest; defaults to the color map path with `.json`. |
| `-o, --output-atlas` | Output atlas PNG path. |

Matching pixels keep their source alpha, while pixels inside a component's bounds
that use another color are cleared. When the manifest records a background color,
a component that shares it is rejected: its pixels would be indistinguishable
from the background pixels filling the gaps inside its bounds. Color maps built
by `create` never assign the background color to a component.

## `crop`

Extract each element using its manifest bounds and reverse recorded rotation and
flip transforms. Outputs are PNG files named after each source image; manifest
paths are reduced to their basename for safety.

```bash
uatlasgen crop vegetation_atlas.png --manifest vegetation_atlas.json --output-dir extracted/
uatlasgen crop vegetation_atlas.png --restore-size
```

The manifest defaults to the atlas filename with a `.json` extension, and the
output directory defaults to `cropped/`.

| Option | Description |
| --- | --- |
| `-m, --manifest` | Atlas manifest; defaults to the atlas path with `.json`. |
| `-o, --output-dir` | Directory for extracted PNG files. Default: `cropped`. |
| `--restore-size` | Rebuild each original `source_size` canvas for trimmed elements. |

## `preview`

Render an annotated copy of an atlas. Each element receives a colored rectangle
and, by default, a label containing its index and source filename.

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

Labels are drawn with an embedded 8x8 bitmap font, so they are legible but not
typeset; `--no-labels` renders only the bounds.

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

The exporters preserve `rotation` and `flip` in uAtlasGen-specific fields.
TexturePacker and Godot consumers only standardize 90-degree rotation;
180/270-degree rotations and flips may require custom handling. The Unity
exporter writes portable JSON rather than a version-specific `.meta` file.

## `validate`

Validate one or more manifests against the bundled JSON Schemas, which are
compiled into the binary.

```bash
uatlasgen validate vegetation_atlas.json component_map.json
uatlasgen validate --kind atlas vegetation_atlas.json
uatlasgen validate --json vegetation_atlas.json component_map.json
```

All supplied manifests are checked before the command exits. Each failure is
reported, and the command exits with status `1` if any manifest is invalid.

Schemas are versioned and embedded from `crates/core/schemas`:

- `atlas-manifest-1.2.schema.json`
- `component-manifest-1.0.schema.json`

## Machine-readable output

Every command accepts `--json`. It then prints a single JSON object on stdout
instead of its text summary:

```json
{"command": "create", "ok": true, "components": 12, "width": 320, "height": 240, "color_map": "map.png", "manifest": "map.json"}
```

Failures keep the same envelope with `"ok": false` and an `"error"` message, and
exit with status `1`:

```json
{"command": "create", "ok": false, "error": "cannot open input image 'missing.png': ..."}
```

`validate` adds per-file details under `"results"`, and `export` lists the written
files under `"files"`. Without `--json`, the commands print their usual text
summary and invalid usage still exits with status `2`.

## Project structure

```text
uatlasgen/
├── Cargo.toml            # workspace; shared version and dependencies
├── crates/
│   ├── core/             # decoding, transforms, MaxRects packing, manifests
│   │   └── schemas/      # JSON Schemas compiled into the binary
│   └── cli/              # `uatlasgen` binary (thin layer over the core crate)
└── samples/              # JPEG XL fixtures for manual testing
```

`uatlasgen-core` has no CLI concerns: it takes paths and returns owned buffers
and manifest structures, so a C ABI for engines can be added without touching the
pipeline.

## Development

```bash
cargo fmt --all --check
cargo clippy --all-targets -- -D warnings
cargo test
cargo build --release
```

`ci.yml` runs formatting, clippy, and tests on Linux and Windows and
cross-compiles the Android binary. `release.yml` triggers on `v*` tags, verifies
that the tag matches the workspace version, builds every target, checks the ELF
header of the Android binary, and publishes the archives to a GitHub release.

Android cross-compilation locally:

```bash
export ANDROID_NDK_HOME="$ANDROID_SDK_ROOT/ndk/27.0.12077973"
toolchain="$ANDROID_NDK_HOME/toolchains/llvm/prebuilt/linux-x86_64/bin"
export CC_aarch64_linux_android="$toolchain/aarch64-linux-android24-clang"
export AR_aarch64_linux_android="$toolchain/llvm-ar"
export CARGO_TARGET_AARCH64_LINUX_ANDROID_LINKER="$CC_aarch64_linux_android"
cargo build --release --target aarch64-linux-android --bin uatlasgen
```

No `cargo-ndk` is needed: the crate graph is pure Rust, so pointing the linker at
the NDK's clang is enough.

The Android artifact is a standalone `aarch64` binary for Termux-style
environments, not a library for an APK.

## License

See [LICENSE](LICENSE) for license details. uAtlasGen is MIT-licensed.
