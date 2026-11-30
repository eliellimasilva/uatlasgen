//! Atlas composition from component color maps.
//!
//! This bridges `create` and `collage`: each component in the component manifest
//! is cut out of the color map by its unique color and packed as
//! `component_<id>.png`.

use std::path::Path;

use image::{Rgba, RgbaImage};
use serde_json::Value;

use crate::atlas::{build_atlas_from_images, BuiltAtlas};
use crate::decode::load_rgba;
use crate::manifest::{Bounds, ComponentManifest};
use crate::schema::{read_manifest, ManifestKind};
use crate::BuildOptions;
use crate::CoreError;

/// Options for `atlas-from-components`.
#[derive(Debug, Clone)]
pub struct ComponentAtlasOptions<'a> {
    /// Component manifest path; defaults to the color map with a `.json` suffix.
    pub manifest: Option<&'a Path>,
    /// Filename recorded in the atlas manifest.
    pub atlas_name: &'a str,
    pub build: BuildOptions,
}

fn invalid(message: impl Into<String>) -> CoreError {
    CoreError::Invalid(message.into())
}

/// Parse `#RRGGBB`, rejecting anything else.
fn parse_hex_color(value: &str) -> Option<[u8; 3]> {
    if value.len() != 7 || !value.starts_with('#') {
        return None;
    }
    let bytes = value.as_bytes();
    if !bytes[1..].iter().all(|byte| byte.is_ascii_hexdigit()) {
        return None;
    }
    let channel = |range: std::ops::Range<usize>| {
        u8::from_str_radix(&value[range], 16).expect("validated hexadecimal digits parse")
    };
    Some([channel(1..3), channel(3..5), channel(5..7)])
}

/// Follow `atlas.elements` ordering-independent lookups on the typed manifest.
fn read_component_manifest(path: &Path) -> Result<ComponentManifest, CoreError> {
    let value: Value = read_manifest(path, Some(ManifestKind::Component))?;
    serde_json::from_value(value)
        .map_err(|error| invalid(format!("invalid component manifest: {error}")))
}

/// Cut every manifest component out of a color map as a transparent RGBA image.
///
/// Returns `(filename, image)` pairs named after the component id, keeping the
/// source alpha of every matched pixel and clearing the others.
pub fn extract_component_images(
    color_map: &RgbaImage,
    manifest: &ComponentManifest,
) -> Result<Vec<(String, RgbaImage)>, CoreError> {
    let (width, height) = color_map.dimensions();
    if (manifest.image.width, manifest.image.height) != (width, height) {
        return Err(invalid(format!(
            "color map is {width}x{height} but the component manifest describes {}x{}",
            manifest.image.width, manifest.image.height
        )));
    }

    let background_color = match manifest.settings.background.as_deref() {
        None => None,
        Some(value) => Some(parse_hex_color(value).ok_or_else(|| {
            invalid(format!(
                "component manifest has an invalid background color: '{value}'"
            ))
        })?),
    };
    if manifest.components.is_empty() {
        return Err(invalid("component manifest has no components"));
    }

    let mut extracted = Vec::with_capacity(manifest.components.len());
    let mut seen_ids: std::collections::HashSet<usize> = std::collections::HashSet::new();
    for entry in &manifest.components {
        if !seen_ids.insert(entry.id) {
            return Err(invalid(format!(
                "component manifest repeats component id {}",
                entry.id
            )));
        }
        let Bounds {
            x,
            y,
            width: box_width,
            height: box_height,
        } = entry.bounds;
        if box_width == 0 || box_height == 0 {
            return Err(invalid(format!(
                "component {} has out-of-range bounds",
                entry.id
            )));
        }
        if x + box_width > width || y + box_height > height {
            return Err(invalid(format!(
                "component {} bounds exceed the color map",
                entry.id
            )));
        }
        let color = parse_hex_color(&entry.color).ok_or_else(|| {
            invalid(format!(
                "component {} has an invalid color: '{}'",
                entry.id, entry.color
            ))
        })?;
        if Some(color) == background_color {
            return Err(invalid(format!(
                "component {} uses the background color {}; regenerate the color map so component colors avoid the background",
                entry.id,
                manifest.settings.background.as_deref().unwrap_or_default()
            )));
        }

        let mut image = RgbaImage::from_pixel(box_width, box_height, Rgba([0, 0, 0, 0]));
        let mut matched = false;
        for offset_y in 0..box_height {
            for offset_x in 0..box_width {
                let pixel = color_map.get_pixel(x + offset_x, y + offset_y);
                if [pixel[0], pixel[1], pixel[2]] == color {
                    image.put_pixel(offset_x, offset_y, *pixel);
                    matched = true;
                }
            }
        }
        if !matched {
            return Err(invalid(format!(
                "component {} color #{:02X}{:02X}{:02X} is not present within its bounds",
                entry.id, color[0], color[1], color[2]
            )));
        }
        extracted.push((format!("component_{}.png", entry.id), image));
    }
    Ok(extracted)
}

/// Pack every component of a color map into an in-memory atlas.
pub fn build_atlas_from_components(
    color_map_path: &Path,
    options: &ComponentAtlasOptions<'_>,
) -> Result<BuiltAtlas, CoreError> {
    let image = load_rgba(color_map_path)?;
    let default_manifest = color_map_path.with_extension("json");
    let manifest_path = options.manifest.unwrap_or(&default_manifest);
    let manifest = read_component_manifest(manifest_path)?;
    let images = extract_component_images(&image, &manifest)?;
    build_atlas_from_images(images, options.atlas_name, &options.build)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::manifest::{ComponentEntry, ComponentSettings, Size};
    use crate::schema::validate_manifest;

    fn manifest() -> ComponentManifest {
        ComponentManifest {
            format: "uAtlasGen.ComponentManifest".to_string(),
            version: "1.0".to_string(),
            source: "blocks.png".to_string(),
            color_map: "map.png".to_string(),
            image: Size {
                width: 9,
                height: 9,
            },
            settings: ComponentSettings {
                threshold: 0,
                connectivity: 8,
                background: None,
                mode: "connected".to_string(),
                edge_trim: 0,
            },
            components: vec![ComponentEntry {
                id: 1,
                color: "#2460F2".to_string(),
                bounds: Bounds {
                    x: 2,
                    y: 2,
                    width: 5,
                    height: 5,
                },
                pixels: 25,
            }],
        }
    }

    fn color_map(color: [u8; 4]) -> RgbaImage {
        RgbaImage::from_pixel(9, 9, Rgba(color))
    }

    #[test]
    fn extracts_only_the_component_color() {
        let mut image = color_map([0, 0, 0, 0]);
        for y in 2..7 {
            for x in 2..7 {
                image.put_pixel(x, y, Rgba([0x24, 0x60, 0xF2, 255]));
            }
        }
        let extracted = extract_component_images(&image, &manifest()).unwrap();
        assert_eq!(extracted.len(), 1);
        assert_eq!(extracted[0].0, "component_1.png");
        assert_eq!(extracted[0].1.dimensions(), (5, 5));
        assert_eq!(
            extracted[0].1.get_pixel(0, 0),
            &Rgba([0x24, 0x60, 0xF2, 255])
        );
        assert_eq!(
            extracted[0].1.get_pixel(4, 4),
            &Rgba([0x24, 0x60, 0xF2, 255])
        );
    }

    #[test]
    fn rejects_a_missing_component_color() {
        let image = color_map([1, 2, 3, 255]);
        let error = extract_component_images(&image, &manifest())
            .unwrap_err()
            .to_string();
        assert!(
            error.contains("is not present within its bounds"),
            "{error}"
        );
    }

    #[test]
    fn rejects_mismatched_color_map_dimensions() {
        let image = RgbaImage::new(4, 4);
        let error = extract_component_images(&image, &manifest())
            .unwrap_err()
            .to_string();
        assert!(error.contains("color map is 4x4"), "{error}");
    }

    #[test]
    fn rejects_component_using_the_background_color() {
        let mut manifest = manifest();
        manifest.settings.background = Some("#101010".to_string());
        manifest.components[0].color = "#101010".to_string();
        let image = color_map([0x10, 0x10, 0x10, 255]);
        let error = extract_component_images(&image, &manifest)
            .unwrap_err()
            .to_string();
        assert!(error.contains("uses the background color"), "{error}");
    }

    #[test]
    fn built_manifest_is_schema_valid() {
        let value = serde_json::to_value(manifest()).unwrap();
        assert_eq!(
            validate_manifest(&value, None).unwrap(),
            ManifestKind::Component
        );
    }
}
