//! Core library for the native uAtlasGen implementation.
//!
//! The crate is intentionally free of CLI concerns: every entry point takes
//! paths or in-memory buffers and returns owned data, so the same code can back
//! the command-line tool and, later, a C ABI.

mod atlas;
mod component_atlas;
mod components;
mod create;
mod decode;
mod error;
mod exporters;
mod extraction;
mod manifest;
mod packing;
mod preview;
mod schema;
mod transform;

pub use atlas::{
    build_atlas, build_atlas_from_images, compose_atlas, discover_images, parse_size, write_atlas,
    BuildOptions, BuiltAtlas, CollageResult,
};
pub use component_atlas::{
    build_atlas_from_components, extract_component_images, ComponentAtlasOptions,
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
pub use exporters::{export_manifest, EXPORT_FORMATS};
pub use extraction::{extract_atlas, extract_components};
pub use manifest::{
    write_component_manifest, write_manifest, AtlasElement, AtlasInfo, AtlasManifest,
    AtlasSettings, Bounds, ComponentEntry, ComponentManifest, ComponentSettings, Flip, Size, Uv,
    ATLAS_MANIFEST_FORMAT, ATLAS_MANIFEST_VERSION, COMPONENT_MANIFEST_FORMAT,
    COMPONENT_MANIFEST_VERSION,
};
pub use packing::{pack_auto, pack_rectangles, PackedRectangle, PackingError, Rectangle};
pub use preview::render_preview;
pub use schema::{
    detect_manifest_kind, load_atlas_manifest, read_manifest, read_manifest_file,
    validate_atlas_structure, validate_manifest, ManifestKind,
};
