//! Atlas manifest structures and JSON serialization.
//!
//! Field names and ordering mirror the Python implementation, and the file is
//! written as two-space indented JSON with a trailing newline so both
//! implementations produce byte-identical manifests for the same inputs.

use std::fs;
use std::path::Path;

use serde::{Deserialize, Serialize};

use crate::CoreError;

pub const ATLAS_MANIFEST_FORMAT: &str = "uAtlasGen.AtlasManifest";
pub const ATLAS_MANIFEST_VERSION: &str = "1.2";
pub const COMPONENT_MANIFEST_FORMAT: &str = "uAtlasGen.ComponentManifest";
pub const COMPONENT_MANIFEST_VERSION: &str = "1.0";

/// Width and height in pixels.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct Size {
    pub width: u32,
    pub height: u32,
}

/// An integer rectangle in atlas or source coordinates.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct Bounds {
    pub x: u32,
    pub y: u32,
    pub width: u32,
    pub height: u32,
}

/// A normalized rectangle inside the atlas texture.
#[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
pub struct Uv {
    pub x: f64,
    pub y: f64,
    pub width: f64,
    pub height: f64,
}

/// Flip applied to a source image before packing.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Flip {
    #[default]
    None,
    Horizontal,
    Vertical,
    Both,
}

impl Flip {
    pub fn horizontal(self) -> bool {
        matches!(self, Self::Horizontal | Self::Both)
    }

    pub fn vertical(self) -> bool {
        matches!(self, Self::Vertical | Self::Both)
    }

    pub fn as_str(self) -> &'static str {
        match self {
            Self::None => "none",
            Self::Horizontal => "horizontal",
            Self::Vertical => "vertical",
            Self::Both => "both",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct AtlasInfo {
    pub file: String,
    pub width: u32,
    pub height: u32,
    pub padding: u32,
    pub extrude: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct AtlasSettings {
    pub filling_position: u8,
    pub allow_rotation: bool,
    pub max_size: Size,
    pub auto_size: bool,
    pub trim: bool,
    pub trim_threshold: u8,
    pub rotate: u16,
    pub flip: Flip,
    pub pot: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct AtlasElement {
    pub id: usize,
    pub source: String,
    pub source_size: Size,
    pub bounds: Bounds,
    pub uv: Uv,
    pub rotation: u16,
    pub flip: Flip,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub trim: Option<Bounds>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct AtlasManifest {
    pub format: String,
    pub version: String,
    #[serde(rename = "type")]
    pub kind: String,
    pub atlas: AtlasInfo,
    pub settings: AtlasSettings,
    pub elements: Vec<AtlasElement>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ComponentSettings {
    pub threshold: u8,
    pub connectivity: u8,
    pub background: Option<String>,
    pub mode: String,
    pub edge_trim: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ComponentEntry {
    pub id: usize,
    pub color: String,
    pub bounds: Bounds,
    pub pixels: usize,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ComponentManifest {
    pub format: String,
    pub version: String,
    pub source: String,
    pub color_map: String,
    pub image: Size,
    pub settings: ComponentSettings,
    pub components: Vec<ComponentEntry>,
}

/// Serialize to the on-disk format: two-space indent, trailing newline.
fn to_json<T: Serialize>(value: &T) -> Result<String, CoreError> {
    let mut text = serde_json::to_string_pretty(value)
        .map_err(|error| CoreError::Invalid(format!("cannot serialize manifest: {error}")))?;
    text.push('\n');
    Ok(text)
}

fn write_json<T: Serialize>(value: &T, path: &Path) -> Result<(), CoreError> {
    if let Some(parent) = path.parent() {
        if !parent.as_os_str().is_empty() {
            fs::create_dir_all(parent).map_err(|error| CoreError::io(path, error))?;
        }
    }
    fs::write(path, to_json(value)?).map_err(|error| CoreError::io(path, error))
}

impl AtlasManifest {
    pub fn to_json(&self) -> Result<String, CoreError> {
        to_json(self)
    }
}

impl ComponentManifest {
    pub fn to_json(&self) -> Result<String, CoreError> {
        to_json(self)
    }
}

/// Write an atlas manifest as UTF-8 JSON with a trailing newline, creating parents.
pub fn write_manifest(manifest: &AtlasManifest, path: &Path) -> Result<(), CoreError> {
    write_json(manifest, path)
}

/// Write a component manifest as UTF-8 JSON with a trailing newline, creating parents.
pub fn write_component_manifest(
    manifest: &ComponentManifest,
    path: &Path,
) -> Result<(), CoreError> {
    write_json(manifest, path)
}
