# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] - 2026-12-02

The Rust implementation is now the only implementation. The Python package was the reference
implementation used to validate the port and has been removed, so nothing in the repository
needs a Python runtime.

### Added

- `uatlasgen` Rust binary covering every command: `create`, `collage`, `atlas-from-components`,
`validate`, `crop`, `preview`, and `export`. JPEG XL is decoded with the pure-Rust `jxl-oxide`,
so the build has no C dependencies and cross-compiles to Android without a codec SDK.
- `collage`: input discovery (explicit paths or directory, optional recursion), trimming with
threshold, flip, forced rotation, automatic 90-degree packing rotation, edge extrusion,
power-of-two sizing, MaxRects packing with the Best Short Side Fit heuristic, atlas PNG, and
manifest `1.2`.
- `create`: connected-component detection with 4/8 connectivity, threshold, `--mode edge-trim`
erosion, background parsing, deterministic component colors, color map PNG, and component
manifest `1.0`.
- `atlas-from-components`: cuts each manifest component out of its color map by the unique
component color and packs the pieces as `component_<id>.png`, without an intermediate directory
of cropped images.
- `validate`: checks atlas and component manifests against the bundled JSON Schemas, which are
compiled into the binary.
- `crop`: manifest-driven extraction of every element as a PNG, undoing packing rotation and
flips, with `--restore-size` for trimmed elements.
- `preview`: annotated bounds overlay with an embedded bitmap-font label; `--no-labels` renders
only the bounds.
- `export`: TexturePacker, Godot, libGDX, and Unity metadata (`-f all` writes every format).
- `--json` on every command: one JSON object with `command`, `ok`, and command-specific fields;
failures print `ok: false` plus an `error` message and exit with status `1`.
- Tests covering packing, transforms, component detection, manifest schemas, extraction, preview
rendering, exporters, and the full `--mode edge-trim` pipeline on a JPEG XL sample.

### Changed

- The workspace moved from `native/` to the repository root: `crates/core` holds the library and
`crates/cli` the `uatlasgen` binary.
- Release tags are `v*` and build `uatlasgen-<version>-<triple>` archives for Linux x64, Windows
x64, and Android arm64. The separate `native-v*` tag series is gone.
- Manifest formats are unchanged: `atlas-manifest-1.2` and `component-manifest-1.0` are still the
schemas, now embedded from `crates/core/schemas`.
- `validate --json` emits `{"command": "validate", "ok": ..., "results": [...]}` instead of a
bare array, matching the report shape of the other commands.
- Component colors never reuse the color-map background color, which previously made background
pixels inside a component's bounds indistinguishable from the component itself.

### Removed

- The Python package `src/uatlasgen`, its pytest suite, the Python benchmarks, `pyproject.toml`,
`MANIFEST.in`, `requirements.txt`, and the workflows that tested and published it to PyPI.
- `native/scripts/check_parity.py`, which compared the native CLI with the removed Python CLI.

### Fixed

- A component manifest whose component color equals its recorded background color is rejected with
an explanatory `ManifestError` instead of an unrelated "color is not present" failure.
- JPEG XL decoder errors name the file being opened, so a decoding failure points at the specific
input instead of a generic message.

## [0.2.0] - 2026-11-29

### Added

- Public Python API exposed from `uatlasgen` (`create_component_map`, `create_atlas`,
  `extract_elements`, `create_preview`, `export_metadata`, `load_manifest`).
- Typed result objects (`ComponentMapResult`, `AtlasResult`, `ExtractionResult`,
  `PreviewResult`, `ExportResult`) with convenience helpers such as `save()` and `load_image()`.
- Library-level modules `core.atlas`, `core.extraction`, and `core.preview`, keeping the CLI
  independent from reusable pipeline logic.
- `build_atlas` and `AtlasImageResult` for composing paths and/or Pillow images entirely in
  memory, with an explicit `save()` step for the PNG and manifest.
- `build_atlas_from_components` bridges `create` and `collage`: it cuts every component out of
  its color map by its unique color and packs the results as `component_<id>.png`, closing the
  loop from detection to a texture atlas with its manifest.
- `TypedDict` definitions for atlas, element, and component manifests.
- Public exception hierarchy rooted at `UatlasgenError` (`ManifestError`, `PackingError`,
  `AtlasError`, `ImageLoadError`) while preserving `ValueError`/`OSError` compatibility.
- `create --mode edge-trim` (and `create_component_map(mode="edge-trim", edge_trim=N)`) removes
  border pixels from each detected region before mapping it, exposing trimmed edge coordinates and
  separating elements joined by thin bridges. The component manifest records `mode` and `edge_trim`.
- `validate --json` and aggregated validation reports for all supplied manifests.
- NumPy-vectorized color-map painting, with a pixel-identical pure-Python fallback. On a
  1024x1024 synthetic image with 323 components, painting dropped from ~219 ms to ~60 ms per
  color map.
- Benchmarks for the full `create` pipeline and for in-memory atlas composition.

### Changed

- All CLI commands now delegate to the public Python API, keeping CLI and library behavior in sync.
- `create_component_map` accepts either an image path or an in-memory Pillow image.
- `create_atlas` accepts explicit image paths or a directory (with optional recursion), plus
  tuple or `WIDTHxHEIGHT` string sizes and numeric or textual packing directions.
- Manifest reading and structural validation now live in `core.manifest` and are shared by
  `crop` and `preview` instead of being duplicated.
- Component pixel indices use compact `array` storage instead of Python integer tuples, and
  `create` releases intermediate images sooner; atlas composition drops originals as soon as
  trim metadata is known.
- Library-level errors no longer mention CLI flags; the commands remain responsible for
  translating failures into usage messages.
- Optional JPEG XL tests now skip automatically when no decoder is installed, and the release
  workflow runs lint, type checking, tests, and a tag/version check before publishing.

### Fixed

- Component manifests now record `settings.background` as `#RRGGBB`, matching the bundled
  JSON Schema instead of writing a bare hex value.
- `validate` reports every invalid manifest and exits with status `1` instead of stopping at
  the first failure with a usage-error exit code.
- Image-open failures are raised as `ImageLoadError`, preserving the previous `OSError`
  handling.

## [0.1.0] - 2026-11-29

### Added

- `create` command for alpha-based connected-component detection and color-map generation.
- `collage` command with MaxRects packing, padding, edge extrusion, automatic sizing, and JSON manifests.
- `crop` command for manifest-driven element extraction with rotation reversal.
- `preview` command for annotated atlas images.
- Optional transparent-border trimming with `--trim` and `--trim-threshold`.
- Forced clockwise rotations (`--rotate 0|90|180|270`) and flips (`--flip none|horizontal|vertical|both`).
- Power-of-two atlas output with `--pot`.
- Input support for PNG, JPEG, JPEG XL, WebP, TGA, BMP, TIFF, and GIF.
- `export` command for TexturePacker, Godot `.tpsheet`, libGDX `.atlas`, and Unity JSON metadata.
- `validate` command plus bundled JSON Schemas for atlas and component manifests.
- Optional NumPy/SciPy connected-component acceleration and a benchmark script.
- CI across Python 3.9-3.14, linting, type checking, coverage, and a tagged-release workflow.

### Changed

- Atlas manifest schema is now version `1.2` with trim, flip, rotation, and power-of-two settings.
- JPEG XL decoding is now an optional extra. `uatlasgen[jxl]` uses MIT-licensed JXLPy;
  `uatlasgen[jxl-gpl]` uses prebuilt GPL-3.0-or-later wheels from `pillow-jxl-plugin`.
- Base installation no longer requires a C++ toolchain or `libjxl` development headers.

### Fixed

- JPEG XL installation failures on systems without development headers no longer block the base package.
- Crop now reverses 180/270-degree rotations and flips in addition to the original 90-degree case.
