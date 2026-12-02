//! Annotated atlas previews (the `preview` command).
//!
//! Bounds and labels are drawn over a copy of the atlas. With `labels` disabled
//! the output is pixel-identical to the Python renderer; labels use an embedded
//! bitmap font, so their glyphs differ from Pillow's default font.

use std::fs;
use std::path::{Path, PathBuf};

use font8x8::{UnicodeFonts, BASIC_FONTS};
use image::{ImageFormat, Rgba, RgbaImage};
use serde_json::Value;

use crate::decode::load_rgba;
use crate::extraction::as_int;
use crate::schema::load_atlas_manifest;
use crate::CoreError;

fn blend(source: Rgba<u8>, destination: Rgba<u8>) -> Rgba<u8> {
    let source_alpha = f64::from(source[3]) / 255.0;
    if source_alpha >= 1.0 {
        return source;
    }
    if source_alpha <= 0.0 {
        return destination;
    }
    let destination_alpha = f64::from(destination[3]) / 255.0;
    let alpha = source_alpha + destination_alpha * (1.0 - source_alpha);
    if alpha <= 0.0 {
        return Rgba([0, 0, 0, 0]);
    }
    let channel = |index: usize| {
        let value = (f64::from(source[index]) * source_alpha
            + f64::from(destination[index]) * destination_alpha * (1.0 - source_alpha))
            / alpha;
        value.round().clamp(0.0, 255.0) as u8
    };
    Rgba([
        channel(0),
        channel(1),
        channel(2),
        (alpha * 255.0).round() as u8,
    ])
}

fn paint(overlay: &mut RgbaImage, x: i64, y: i64, pixel: Rgba<u8>) {
    if x < 0 || y < 0 {
        return;
    }
    let (x, y) = (x as u32, y as u32);
    if x < overlay.width() && y < overlay.height() {
        overlay.put_pixel(x, y, pixel);
    }
}

/// Draw a `width`-pixel rectangle outline, matching Pillow's `ImageDraw`.
fn outline(
    overlay: &mut RgbaImage,
    x: i64,
    y: i64,
    width: i64,
    height: i64,
    thickness: i64,
    color: Rgba<u8>,
) {
    for inset in 0..thickness {
        let (left, top) = (x + inset, y + inset);
        let (right, bottom) = (x + width - 1 - inset, y + height - 1 - inset);
        if right < left || bottom < top {
            return;
        }
        for column in left..=right {
            paint(overlay, column, top, color);
            paint(overlay, column, bottom, color);
        }
        for row in top..=bottom {
            paint(overlay, left, row, color);
            paint(overlay, right, row, color);
        }
    }
}

fn text_width(text: &str) -> i64 {
    8 * text.chars().count() as i64
}

fn draw_text(overlay: &mut RgbaImage, x: i64, y: i64, text: &str, color: Rgba<u8>) {
    let mut cursor = x;
    for character in text.chars() {
        if let Some(glyph) = BASIC_FONTS.get(character) {
            for (row, bits) in glyph.iter().enumerate() {
                for column in 0..8 {
                    if bits & (1 << column) != 0 {
                        paint(overlay, cursor + column, y + row as i64, color);
                    }
                }
            }
        }
        cursor += 8;
    }
}

/// Render element bounds and labels over a copy of the atlas.
pub fn render_preview(
    atlas_path: &Path,
    manifest_path: &Path,
    output_path: &Path,
    labels: bool,
) -> Result<PathBuf, CoreError> {
    let manifest = load_atlas_manifest(manifest_path, false)?;
    let metadata = manifest
        .get("atlas")
        .expect("structure validation guarantees atlas");
    let expected_width = metadata.get("width").and_then(as_int).unwrap_or_default();
    let expected_height = metadata.get("height").and_then(as_int).unwrap_or_default();
    let image = load_rgba(atlas_path)?;
    if (i64::from(image.width()), i64::from(image.height())) != (expected_width, expected_height) {
        return Err(CoreError::Invalid(
            "atlas dimensions do not match manifest".to_string(),
        ));
    }

    let elements = manifest
        .get("elements")
        .and_then(Value::as_array)
        .expect("structure validation guarantees elements");
    let mut overlay = RgbaImage::from_pixel(image.width(), image.height(), Rgba([0, 0, 0, 0]));
    for (offset, element) in elements.iter().enumerate() {
        let index = offset + 1;
        let bounds = element
            .get("bounds")
            .filter(|value| value.is_object())
            .ok_or_else(|| {
                CoreError::Invalid(format!("manifest element {index} has invalid bounds"))
            })?;
        let coordinate = |name: &str| bounds.get(name).and_then(as_int);
        let (x, y, width, height) = match (
            coordinate("x"),
            coordinate("y"),
            coordinate("width"),
            coordinate("height"),
        ) {
            (Some(x), Some(y), Some(width), Some(height)) => (x, y, width, height),
            _ => {
                return Err(CoreError::Invalid(format!(
                    "manifest element {index} has invalid bounds"
                )))
            }
        };
        if x < 0
            || y < 0
            || width <= 0
            || height <= 0
            || x + width > i64::from(image.width())
            || y + height > i64::from(image.height())
        {
            return Err(CoreError::Invalid(format!(
                "manifest element {index} has out-of-range bounds"
            )));
        }

        let color = Rgba([
            255,
            (64 + (index as i64 * 67) % 192) as u8,
            (32 + (index as i64 * 113) % 224) as u8,
            255,
        ]);
        outline(&mut overlay, x, y, width, height, 2, color);
        if labels {
            let source = element
                .get("source")
                .and_then(Value::as_str)
                .map(str::to_string)
                .unwrap_or_else(|| index.to_string());
            let label = format!("{index}: {source}");
            let label_height = 8;
            let label_y = (y - label_height - 4).max(0);
            let label_width = text_width(&label);
            for row in label_y..=(label_y + label_height + 4) {
                for column in x..=(x + label_width + 4) {
                    paint(&mut overlay, column, row, Rgba([0, 0, 0, 190]));
                }
            }
            draw_text(
                &mut overlay,
                x + 2,
                label_y + 2,
                &label,
                Rgba([255, 255, 255, 255]),
            );
        }
    }

    let mut result = image;
    for (x, y, pixel) in overlay.enumerate_pixels() {
        if pixel[3] != 0 {
            let destination = *result.get_pixel(x, y);
            result.put_pixel(x, y, blend(*pixel, destination));
        }
    }

    if let Some(parent) = output_path.parent() {
        if !parent.as_os_str().is_empty() {
            fs::create_dir_all(parent).map_err(|error| CoreError::io(output_path, error))?;
        }
    }
    result
        .save_with_format(output_path, ImageFormat::Png)
        .map_err(|error| CoreError::io(output_path, error))?;
    Ok(output_path.to_path_buf())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fixture(directory: &Path) -> (PathBuf, PathBuf) {
        let image = RgbaImage::from_pixel(8, 8, Rgba([10, 20, 30, 255]));
        let atlas = directory.join("atlas.png");
        image.save(&atlas).unwrap();
        let manifest = serde_json::json!({
            "format": "uAtlasGen.AtlasManifest",
            "atlas": {"width": 8, "height": 8},
            "elements": [
                {
                    "id": 1,
                    "source": "a.png",
                    "bounds": {"x": 1, "y": 1, "width": 5, "height": 5}
                }
            ]
        });
        let manifest_path = directory.join("atlas.json");
        fs::write(&manifest_path, manifest.to_string()).unwrap();
        (atlas, manifest_path)
    }

    #[test]
    fn draws_bounds_without_labels() {
        let directory = tempfile::tempdir().unwrap();
        let (atlas, manifest) = fixture(directory.path());
        let output = directory.path().join("preview.png");

        let path = render_preview(&atlas, &manifest, &output, false).unwrap();

        let rendered = load_rgba(&path).unwrap();
        assert_eq!(rendered.dimensions(), (8, 8));
        assert_eq!(*rendered.get_pixel(0, 0), Rgba([10, 20, 30, 255]));
        assert_ne!(*rendered.get_pixel(1, 1), Rgba([10, 20, 30, 255]));
        assert_ne!(*rendered.get_pixel(2, 3), Rgba([10, 20, 30, 255]));
        assert_eq!(*rendered.get_pixel(3, 3), Rgba([10, 20, 30, 255]));
        assert_eq!(*rendered.get_pixel(6, 6), Rgba([10, 20, 30, 255]));
        assert_eq!(rendered.get_pixel(1, 1)[0], 255);
    }

    #[test]
    fn draws_labels_over_the_bounds() {
        let directory = tempfile::tempdir().unwrap();
        let (atlas, manifest) = fixture(directory.path());
        let output = directory.path().join("preview.png");

        let path = render_preview(&atlas, &manifest, &output, true).unwrap();

        let rendered = load_rgba(&path).unwrap();
        // The label background starts above the bounds and darkens the atlas.
        assert_ne!(*rendered.get_pixel(1, 0), Rgba([10, 20, 30, 255]));
        assert!(!rendered
            .pixels()
            .all(|pixel| *pixel == Rgba([10, 20, 30, 255])));
    }

    #[test]
    fn rejects_an_atlas_that_does_not_match_the_manifest() {
        let directory = tempfile::tempdir().unwrap();
        let (atlas, manifest) = fixture(directory.path());
        let manifest_text = fs::read_to_string(&manifest)
            .unwrap()
            .replace("\"width\":8,\"height\":8", "\"width\":9,\"height\":8");
        fs::write(&manifest, manifest_text).unwrap();

        let error =
            render_preview(&atlas, &manifest, &directory.path().join("p.png"), false).unwrap_err();
        assert!(error.to_string().contains("atlas dimensions do not match"));
    }
}
