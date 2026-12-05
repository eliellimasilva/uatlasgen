//! Manifest-driven extraction of atlas elements (the `crop` command).

use std::collections::HashSet;
use std::fs;
use std::path::{Path, PathBuf};

use image::{imageops, ImageFormat, RgbaImage};
use serde_json::Value;

use crate::decode::load_rgba;
use crate::manifest::ComponentManifest;
use crate::schema::{detect_manifest_kind, load_atlas_manifest, read_manifest, read_manifest_file};
use crate::transform::{flip, rotate_clockwise};
use crate::CoreError;

const SUPPORTED_ROTATIONS: [i64; 4] = [0, 90, 180, 270];

/// Read an integer from a JSON number or string.
pub(crate) fn as_int(value: &Value) -> Option<i64> {
    match value {
        Value::Number(number) => number
            .as_i64()
            .or_else(|| number.as_f64().map(|value| value.trunc() as i64)),
        Value::String(text) => text.trim().parse::<i64>().ok(),
        _ => None,
    }
}

/// Return the final path component after normalizing Windows separators.
pub(crate) fn source_basename(source: &str) -> String {
    source
        .replace('\\', "/")
        .rsplit('/')
        .next()
        .unwrap_or_default()
        .to_string()
}

/// Replace the final extension with `.png`, appending it when there is none.
pub(crate) fn png_name(filename: &str) -> String {
    match filename.rfind('.') {
        Some(position) if position > 0 => format!("{}.png", &filename[..position]),
        _ => format!("{filename}.png"),
    }
}

fn element_bounds(element: &Value, index: usize) -> Result<(i64, i64, i64, i64), CoreError> {
    let bounds = element
        .get("bounds")
        .filter(|value| value.is_object())
        .ok_or_else(|| {
            CoreError::Invalid(format!("manifest element {index} has invalid bounds"))
        })?;
    let coordinate = |name: &str| bounds.get(name).and_then(as_int);
    match (
        coordinate("x"),
        coordinate("y"),
        coordinate("width"),
        coordinate("height"),
    ) {
        (Some(x), Some(y), Some(width), Some(height)) => Ok((x, y, width, height)),
        _ => Err(CoreError::Invalid(format!(
            "manifest element {index} has invalid bounds"
        ))),
    }
}

fn undo_rotation(image: RgbaImage, rotation: i64) -> RgbaImage {
    rotate_clockwise(image, ((360 - rotation) % 360) as u16)
}

fn undo_flip(image: RgbaImage, name: &str) -> RgbaImage {
    flip(
        image,
        matches!(name, "horizontal" | "both"),
        matches!(name, "vertical" | "both"),
    )
}

fn restore_element_size(
    image: RgbaImage,
    element: &Value,
    index: usize,
) -> Result<RgbaImage, CoreError> {
    let source_size = element
        .get("source_size")
        .filter(|value| value.is_object())
        .ok_or_else(|| {
            CoreError::Invalid(format!(
                "manifest element {index} has no source_size for restore_size"
            ))
        })?;
    let dimension = |name: &str| source_size.get(name).and_then(as_int);
    let (source_width, source_height) = match (dimension("width"), dimension("height")) {
        (Some(width), Some(height)) => (width, height),
        _ => {
            return Err(CoreError::Invalid(format!(
                "manifest element {index} has invalid source_size"
            )))
        }
    };
    if source_width <= 0 || source_height <= 0 {
        return Err(CoreError::Invalid(format!(
            "manifest element {index} has invalid source_size"
        )));
    }

    let trim = match element.get("trim") {
        None | Some(Value::Null) => {
            if (i64::from(image.width()), i64::from(image.height()))
                != (source_width, source_height)
            {
                return Err(CoreError::Invalid(format!(
                    "manifest element {index} cannot be restored to {source_width}x{source_height} from a {}x{} element",
                    image.width(),
                    image.height()
                )));
            }
            return Ok(image);
        }
        Some(value) if value.is_object() => value,
        _ => {
            return Err(CoreError::Invalid(format!(
                "manifest element {index} has invalid trim metadata"
            )))
        }
    };
    let field = |name: &str| trim.get(name).and_then(as_int);
    let (x, y, width, height) = match (field("x"), field("y"), field("width"), field("height")) {
        (Some(x), Some(y), Some(width), Some(height)) => (x, y, width, height),
        _ => {
            return Err(CoreError::Invalid(format!(
                "manifest element {index} has invalid trim metadata"
            )))
        }
    };
    if x < 0 || y < 0 || width <= 0 || height <= 0 {
        return Err(CoreError::Invalid(format!(
            "manifest element {index} has out-of-range trim metadata"
        )));
    }
    if x + width > source_width || y + height > source_height {
        return Err(CoreError::Invalid(format!(
            "manifest element {index} trim metadata exceeds source_size"
        )));
    }
    if (i64::from(image.width()), i64::from(image.height())) != (width, height) {
        return Err(CoreError::Invalid(format!(
            "manifest element {index} trim size {width}x{height} does not match extracted size {}x{}",
            image.width(),
            image.height()
        )));
    }
    let mut canvas = RgbaImage::new(source_width as u32, source_height as u32);
    imageops::overlay(&mut canvas, &image, x, y);
    Ok(canvas)
}

/// Extract the bounding box of every component described by a component manifest.
///
/// This lets `crop` consume the manifests produced by `create`: each component is
/// cut out of the supplied image (which is usually the original source image or
/// the color map) using its recorded bounds.
pub fn extract_components(
    image_path: &Path,
    manifest_path: &Path,
    output_dir: &Path,
) -> Result<Vec<PathBuf>, CoreError> {
    let manifest_value =
        read_manifest(manifest_path, Some(crate::schema::ManifestKind::Component))?;
    let manifest: ComponentManifest = serde_json::from_value(manifest_value)
        .map_err(|error| CoreError::Invalid(format!("invalid component manifest: {error}")))?;
    let image = load_rgba(image_path)?;
    if (image.width(), image.height()) != (manifest.image.width, manifest.image.height) {
        return Err(CoreError::Invalid(format!(
            "image dimensions do not match manifest: image is {}x{}, manifest says {}x{}",
            image.width(),
            image.height(),
            manifest.image.width,
            manifest.image.height
        )));
    }
    if manifest.components.is_empty() {
        return Err(CoreError::Invalid(
            "component manifest has no components".to_string(),
        ));
    }

    fs::create_dir_all(output_dir).map_err(|error| CoreError::io(output_dir, error))?;
    let mut outputs = Vec::with_capacity(manifest.components.len());
    let mut filenames: HashSet<String> = HashSet::new();
    for entry in &manifest.components {
        let x = i64::from(entry.bounds.x);
        let y = i64::from(entry.bounds.y);
        let width = i64::from(entry.bounds.width);
        let height = i64::from(entry.bounds.height);
        if width <= 0 || height <= 0 {
            return Err(CoreError::Invalid(format!(
                "component {} has invalid bounds",
                entry.id
            )));
        }
        if x < 0 || y < 0 {
            return Err(CoreError::Invalid(format!(
                "component {} has out-of-range bounds",
                entry.id
            )));
        }
        if x + width > i64::from(image.width()) || y + height > i64::from(image.height()) {
            return Err(CoreError::Invalid(format!(
                "component {} bounds exceed the image",
                entry.id
            )));
        }
        let filename = format!("component_{}.png", entry.id);
        if !filenames.insert(filename.to_lowercase()) {
            return Err(CoreError::Invalid(format!(
                "multiple components map to the same output filename: {filename}"
            )));
        }
        let cropped =
            imageops::crop_imm(&image, x as u32, y as u32, width as u32, height as u32).to_image();
        let destination = output_dir.join(&filename);
        cropped
            .save_with_format(&destination, ImageFormat::Png)
            .map_err(|error| CoreError::io(&destination, error))?;
        outputs.push(destination);
    }
    Ok(outputs)
}

struct Extracted {
    x: u32,
    y: u32,
    width: u32,
    height: u32,
    rotation: i64,
    flip: String,
    filename: String,
    index: usize,
}

/// Extract manifest elements as PNG files and undo packing transforms.
pub fn extract_atlas(
    atlas_path: &Path,
    manifest_path: &Path,
    output_dir: &Path,
    restore_size: bool,
) -> Result<Vec<PathBuf>, CoreError> {
    let manifest_value = read_manifest_file(manifest_path)?;
    let kind = detect_manifest_kind(&manifest_value)?;
    if kind == crate::schema::ManifestKind::Component {
        return extract_components(atlas_path, manifest_path, output_dir);
    }
    let manifest = load_atlas_manifest(manifest_path, true)?;
    let metadata = manifest
        .get("atlas")
        .expect("structure validation guarantees atlas");
    let manifest_width = metadata.get("width").and_then(as_int).unwrap_or_default();
    let manifest_height = metadata.get("height").and_then(as_int).unwrap_or_default();
    let atlas = load_rgba(atlas_path)?;
    if (i64::from(atlas.width()), i64::from(atlas.height())) != (manifest_width, manifest_height) {
        return Err(CoreError::Invalid(format!(
            "atlas dimensions do not match manifest: image is {}x{}, manifest says {manifest_width}x{manifest_height}",
            atlas.width(),
            atlas.height()
        )));
    }

    let elements = manifest
        .get("elements")
        .and_then(Value::as_array)
        .expect("structure validation guarantees elements");
    let mut prepared: Vec<Extracted> = Vec::with_capacity(elements.len());
    let mut filenames: HashSet<String> = HashSet::new();
    for (offset, element) in elements.iter().enumerate() {
        let index = offset + 1;
        if !element.is_object() {
            return Err(CoreError::Invalid(format!(
                "manifest element {index} must be an object"
            )));
        }
        let (x, y, width, height) = element_bounds(element, index)?;
        let rotation = element
            .get("rotation")
            .map_or(Some(0), as_int)
            .ok_or_else(|| {
                CoreError::Invalid(format!(
                    "manifest element {index} has invalid coordinates or rotation"
                ))
            })?;
        let flip_value = element.get("flip").cloned().unwrap_or(Value::from("none"));
        let flip_name = flip_value.as_str().unwrap_or_default();
        if x < 0 || y < 0 || width <= 0 || height <= 0 {
            return Err(CoreError::Invalid(format!(
                "manifest element {index} has out-of-range bounds"
            )));
        }
        if x + width > i64::from(atlas.width()) || y + height > i64::from(atlas.height()) {
            return Err(CoreError::Invalid(format!(
                "manifest element {index} extends beyond atlas dimensions"
            )));
        }
        if !SUPPORTED_ROTATIONS.contains(&rotation) {
            return Err(CoreError::Invalid(format!(
                "manifest element {index} uses unsupported rotation {rotation}"
            )));
        }
        if !matches!(flip_name, "none" | "horizontal" | "vertical" | "both") {
            return Err(CoreError::Invalid(format!(
                "manifest element {index} uses unsupported flip {flip_value}"
            )));
        }
        let source = element
            .get("source")
            .and_then(Value::as_str)
            .filter(|value| !value.trim().is_empty())
            .ok_or_else(|| {
                CoreError::Invalid(format!("manifest element {index} has no source filename"))
            })?;
        let filename = source_basename(source);
        if filename.is_empty() || filename == "." || filename == ".." {
            return Err(CoreError::Invalid(format!(
                "manifest element {index} has an invalid source filename"
            )));
        }
        let output_name = png_name(&filename);
        if !filenames.insert(output_name.to_lowercase()) {
            return Err(CoreError::Invalid(format!(
                "multiple manifest elements map to the same output filename: {output_name}"
            )));
        }
        prepared.push(Extracted {
            x: x as u32,
            y: y as u32,
            width: width as u32,
            height: height as u32,
            rotation,
            flip: flip_name.to_string(),
            filename: output_name,
            index,
        });
    }

    fs::create_dir_all(output_dir).map_err(|error| CoreError::io(output_dir, error))?;
    let mut outputs = Vec::with_capacity(prepared.len());
    for item in prepared {
        let mut image =
            imageops::crop_imm(&atlas, item.x, item.y, item.width, item.height).to_image();
        image = undo_rotation(image, item.rotation);
        image = undo_flip(image, &item.flip);
        if restore_size {
            image = restore_element_size(image, &elements[item.index - 1], item.index)?;
        }
        let destination = output_dir.join(&item.filename);
        image
            .save_with_format(&destination, ImageFormat::Png)
            .map_err(|error| CoreError::io(&destination, error))?;
        outputs.push(destination);
    }
    Ok(outputs)
}

#[cfg(test)]
mod tests {
    use super::*;
    use image::Rgba;

    fn atlas_fixture(directory: &Path) -> (PathBuf, PathBuf) {
        // 4x2 atlas: left half red, right half blue.
        let mut atlas = RgbaImage::new(4, 2);
        for (x, _y, pixel) in atlas.enumerate_pixels_mut() {
            *pixel = if x < 2 {
                Rgba([255, 0, 0, 255])
            } else {
                Rgba([0, 0, 255, 255])
            };
        }
        let atlas_path = directory.join("atlas.png");
        atlas.save(&atlas_path).unwrap();
        let manifest = serde_json::json!({
            "format": "uAtlasGen.AtlasManifest",
            "version": "1.2",
            "type": "texture-atlas",
            "atlas": {"file": "atlas.png", "width": 4, "height": 2, "padding": 0, "extrude": 0},
            "settings": {},
            "elements": [
                {
                    "id": 1,
                    "source": "sprites/red.png",
                    "source_size": {"width": 2, "height": 2},
                    "bounds": {"x": 0, "y": 0, "width": 2, "height": 2},
                    "uv": {"x": 0.0, "y": 0.0, "width": 0.5, "height": 1.0},
                    "rotation": 0
                },
                {
                    "id": 2,
                    "source": "blue.png",
                    "source_size": {"width": 4, "height": 2},
                    "bounds": {"x": 2, "y": 0, "width": 2, "height": 2},
                    "uv": {"x": 0.5, "y": 0.0, "width": 0.5, "height": 1.0},
                    "rotation": 90,
                    "trim": {"x": 1, "y": 0, "width": 2, "height": 2}
                }
            ]
        });
        let manifest_path = directory.join("atlas.json");
        fs::write(
            &manifest_path,
            serde_json::to_string_pretty(&manifest).unwrap(),
        )
        .unwrap();
        (atlas_path, manifest_path)
    }

    #[test]
    fn extracts_elements_and_undoes_rotation() {
        let directory = tempfile::tempdir().unwrap();
        let (atlas, manifest) = atlas_fixture(directory.path());
        let output = directory.path().join("cropped");

        let files = extract_atlas(&atlas, &manifest, &output, false).unwrap();

        assert_eq!(files.len(), 2);
        assert_eq!(files[0].file_name().unwrap(), "red.png");
        assert_eq!(files[1].file_name().unwrap(), "blue.png");
        let blue = crate::decode::load_rgba(&files[1]).unwrap();
        // A 90-degree atlas rotation is undone by rotating the crop back.
        assert_eq!(blue.dimensions(), (2, 2));
        assert_eq!(*blue.get_pixel(0, 0), Rgba([0, 0, 255, 255]));
    }

    #[test]
    fn restores_trimmed_elements_to_source_size() {
        let directory = tempfile::tempdir().unwrap();
        let (atlas, manifest) = atlas_fixture(directory.path());
        let output = directory.path().join("restored");

        let files = extract_atlas(&atlas, &manifest, &output, true).unwrap();

        let blue = crate::decode::load_rgba(&files[1]).unwrap();
        assert_eq!(blue.dimensions(), (4, 2));
        assert_eq!(*blue.get_pixel(1, 0), Rgba([0, 0, 255, 255]));
        assert_eq!(blue.get_pixel(0, 0)[3], 0);
        assert_eq!(blue.get_pixel(3, 1)[3], 0);
    }

    #[test]
    fn rejects_duplicate_output_names() {
        let directory = tempfile::tempdir().unwrap();
        let atlas = RgbaImage::from_pixel(2, 2, Rgba([1, 2, 3, 255]));
        let atlas_path = directory.path().join("atlas.png");
        atlas.save(&atlas_path).unwrap();
        let manifest = serde_json::json!({
            "format": "uAtlasGen.AtlasManifest",
            "atlas": {"width": 2, "height": 2},
            "elements": [
                {"bounds": {"x": 0, "y": 0, "width": 1, "height": 1}, "source": "a.png"},
                {"bounds": {"x": 1, "y": 1, "width": 1, "height": 1}, "source": "dir/a.png"}
            ]
        });
        let manifest_path = directory.path().join("atlas.json");
        fs::write(&manifest_path, manifest.to_string()).unwrap();

        let error = extract_atlas(
            &atlas_path,
            &manifest_path,
            &directory.path().join("out"),
            false,
        )
        .unwrap_err();
        assert!(
            error.to_string().contains("same output filename"),
            "{error}"
        );
    }

    #[test]
    fn rejects_dimension_mismatch() {
        let directory = tempfile::tempdir().unwrap();
        let (atlas, manifest) = atlas_fixture(directory.path());
        let error = extract_atlas(&atlas, &manifest, &directory.path().join("out"), false);
        assert!(error.is_ok());

        let manifest_text = fs::read_to_string(&manifest).unwrap().replace(
            "\"width\": 4,\n    \"height\": 2",
            "\"width\": 8,\n    \"height\": 2",
        );
        fs::write(&manifest, manifest_text).unwrap();
        let error =
            extract_atlas(&atlas, &manifest, &directory.path().join("out"), false).unwrap_err();
        assert!(
            error.to_string().contains("atlas dimensions do not match"),
            "{error}"
        );
    }
}
