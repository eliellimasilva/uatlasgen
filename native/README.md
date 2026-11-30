# uAtlasGen — native implementation

A Rust implementation of uAtlasGen that produces the same atlases and manifests
as the Python package, without a Python runtime. The whole stack is pure Rust:
image decoding uses the `image` crate, and JPEG XL decoding uses
[`jxl-oxide`](https://github.com/tirr-c/jxl-oxide), so there are no C
dependencies and cross-compilation needs no codec SDK.

## Layout

```text
native/
├── Cargo.toml            # workspace; shared version and dependencies
├── crates/
│   ├── core/             # decoding, transforms, MaxRects packing, manifests
│   └── cli/              # `uatlasgen` binary (thin layer over the core crate)
└── scripts/
    └── check_parity.py   # compares the native CLI with the Python CLI
```

`uatlasgen-core` has no CLI concerns: it takes paths and returns owned buffers
and manifest structures, so a C ABI for engines can be added without touching
the pipeline.

## Status

Implemented:

- `collage`: discovery (explicit paths or directory, optional recursion),
  trimming with threshold, flip, forced rotation, automatic 90-degree packing
  rotation, edge extrusion, power-of-two sizing, MaxRects packing with the Best
  Short Side Fit heuristic, atlas PNG, and manifest `1.2`.
- `create`: connected-component detection with 4/8 connectivity, threshold,
  `--mode edge-trim` erosion, background parsing, deterministic component
  colors, color map PNG, and component manifest `1.0`.
- `--json` reports identical to the Python CLI (same envelope and keys).

Not yet ported: `atlas-from-components`, `crop`, `preview`, `export`, and
`validate`.

Parity is checked directly against the Python implementation: for the same
inputs, the manifests are byte-identical and the images pixel-identical
(verified with PNG and JPEG XL sources, including trimming, extrusion,
rotation, padding, power-of-two output, and both component modes).
`scripts/check_parity.py` automates this comparison and runs in `native-ci.yml`;
it also checks that both CLIs agree on exit statuses for failures.

## Usage

```bash
uatlasgen create sprites.png color_map.png
uatlasgen create sprites.png color_map.png --mode edge-trim --edge-trim 2 --json
uatlasgen collage -i leaf_01.png leaf_02.png -o vegetation_atlas.png
uatlasgen collage -d ./vegetation/ -r -o vegetation_atlas.png --json
uatlasgen collage -d ./vegetation/ -o atlas.png -p 2 -e 1 -t --pot -a -f 1 -j 4
```

The option set matches the Python CLI. Manifests are interchangeable between
both implementations.

## Building

Requires Rust 1.85 or newer.

```bash
cargo build --release                 # host binary in target/release/uatlasgen
cargo test
cargo fmt --all --check
cargo clippy --all-targets -- -D warnings

# Requires Python 3.10+ with Pillow and jsonschema installed.
python scripts/check_parity.py --binary target/release/uatlasgen
```

### Release targets

| Target | Triple | Runner |
| --- | --- | --- |
| Linux x64 | `x86_64-unknown-linux-gnu` | `ubuntu-22.04` |
| Windows x64 | `x86_64-pc-windows-msvc` | `windows-2022` |
| Android arm64 (Termux) | `aarch64-linux-android` | `ubuntu-22.04` + NDK r27 |

`native-ci.yml` runs formatting, clippy, tests on Linux and Windows,
cross-compiles the Android binary, and checks output parity against the Python
package. `native-release.yml` triggers on
`native-v*` tags (separate from the `v*` tags that publish the Python package),
verifies that the tag matches the workspace version, builds every target,
checks the ELF header of the Android binary, and publishes the archives to a
GitHub release.

Android cross-compilation locally:

```bash
export ANDROID_NDK_HOME="$ANDROID_SDK_ROOT/ndk/27.0.12077973"
cargo install cargo-ndk --locked
cargo ndk -t arm64-v8a -p 24 build --release
```

The Android artifact is a standalone `aarch64` binary for Termux-style
environments, not a library for an APK.
