//! Core library for the native uAtlasGen implementation.
//!
//! The crate is intentionally free of CLI concerns: every entry point takes
//! paths or in-memory buffers and returns owned data, so the same code can back
//! the command-line tool and, later, a C ABI.

mod atlas;
mod components;
mod create;
mod decode;
mod error;
mod manifest;
mod packing;
mod transform;

pub use atlas::{
    build_atlas, compose_atlas, discover_images, parse_size, BuildOptions, BuiltAtlas,
    CollageResult,
};
pub use components::{
    component_colors, detect_components, hex_color, parse_background, trim_edges, Component,
    Detection,
};
pub use create::{
    create_component_map, write_component_map, ComponentMap, ComponentMode, CreateOptions,
};
pub use decode::{is_supported_extension, load_rgba, SUPPORTED_EXTENSIONS};
pub use error::CoreError;
pub use manifest::{
    write_component_manifest, write_manifest, AtlasElement, AtlasInfo, AtlasManifest,
    AtlasSettings, Bounds, ComponentEntry, ComponentManifest, ComponentSettings, Flip, Size, Uv,
    ATLAS_MANIFEST_FORMAT, ATLAS_MANIFEST_VERSION, COMPONENT_MANIFEST_FORMAT,
    COMPONENT_MANIFEST_VERSION,
};
pub use packing::{pack_auto, pack_rectangles, PackedRectangle, PackingError, Rectangle};
