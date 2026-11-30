//! Image input decoding for every supported raster format.
//!
//! JPEG XL has no decoder in the `image` crate, so `.jxl` files are decoded with
//! `jxl-oxide`, a pure-Rust implementation. That keeps the whole crate free of C
//! dependencies, which is what makes cross-compilation to Android straightforward.

use std::fs::File;
use std::io::BufReader;
use std::path::Path;
use std::sync::Once;

use image::{DynamicImage, ImageReader, RgbaImage};

use crate::CoreError;

/// Lowercase extensions accepted as atlas inputs.
pub const SUPPORTED_EXTENSIONS: &[&str] = &[
    "bmp", "gif", "jpeg", "jpg", "jxl", "png", "tga", "tif", "tiff", "webp",
];

static REGISTER_JXL: Once = Once::new();

/// Return true when `path` has a supported image extension.
pub fn is_supported_extension(path: &Path) -> bool {
    path.extension()
        .and_then(|extension| extension.to_str())
        .map(|extension| SUPPORTED_EXTENSIONS.contains(&extension.to_lowercase().as_str()))
        .unwrap_or(false)
}

/// Human-readable list of supported formats, for error messages.
pub fn supported_extension_list() -> String {
    let mut names: Vec<String> = SUPPORTED_EXTENSIONS
        .iter()
        .map(|extension| extension.to_uppercase())
        .collect();
    names.sort();
    names.join(", ")
}

fn is_jxl(path: &Path) -> bool {
    path.extension()
        .and_then(|extension| extension.to_str())
        .map(|extension| extension.eq_ignore_ascii_case("jxl"))
        .unwrap_or(false)
}

fn decode_jxl(path: &Path) -> Result<DynamicImage, String> {
    REGISTER_JXL.call_once(|| {
        jxl_oxide::integration::register_image_decoding_hook();
    });
    let file = File::open(path).map_err(|error| error.to_string())?;
    let decoder = jxl_oxide::integration::JxlDecoder::new(BufReader::new(file))
        .map_err(|error| error.to_string())?;
    DynamicImage::from_decoder(decoder).map_err(|error| error.to_string())
}

/// Decode any supported image into an 8-bit RGBA buffer.
///
/// Errors name the offending file so a batch run reports which input failed.
pub fn load_rgba(path: &Path) -> Result<RgbaImage, CoreError> {
    let dynamic = if is_jxl(path) {
        decode_jxl(path).map_err(|message| CoreError::Image {
            path: path.display().to_string(),
            message,
        })?
    } else {
        let reader = ImageReader::open(path)
            .map_err(|error| CoreError::Image {
                path: path.display().to_string(),
                message: error.to_string(),
            })?
            .with_guessed_format()
            .map_err(|error| CoreError::Image {
                path: path.display().to_string(),
                message: error.to_string(),
            })?;
        reader.decode().map_err(|error| CoreError::Image {
            path: path.display().to_string(),
            message: error.to_string(),
        })?
    };
    Ok(dynamic.to_rgba8())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn recognises_supported_extensions_case_insensitively() {
        assert!(is_supported_extension(Path::new("sprite.PNG")));
        assert!(is_supported_extension(Path::new("leaf.jxl")));
        assert!(!is_supported_extension(Path::new("notes.txt")));
        assert!(!is_supported_extension(Path::new("no-extension")));
    }

    #[test]
    fn extension_list_is_sorted_and_upper_case() {
        assert_eq!(supported_extension_list().split(", ").next(), Some("BMP"));
    }
}
