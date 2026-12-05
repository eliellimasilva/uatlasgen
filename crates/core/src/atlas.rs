//! Input discovery, atlas composition, and manifest generation.
//!
//! This is the library-level implementation behind the `collage` command. It is
//! free of CLI concerns so the same pipeline can be reused by a C ABI later.

use std::collections::HashMap;
use std::fs;
use std::path::{Path, PathBuf};

use image::{ImageFormat, RgbaImage};
use rayon::prelude::*;

use crate::decode::{is_supported_extension, load_rgba, supported_extension_list};
use crate::manifest::{
    write_manifest, AtlasElement, AtlasInfo, AtlasManifest, AtlasSettings, Bounds, Flip, Size, Uv,
    ATLAS_MANIFEST_FORMAT, ATLAS_MANIFEST_VERSION,
};
use crate::packing::{
    pack_auto, pack_rectangles, power_of_two_at_least, PackedRectangle, Rectangle,
};
use crate::transform::{extrude, flip, rotate_clockwise, trim_alpha};
use crate::CoreError;

/// Layout options shared by every command that produces an atlas.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BuildOptions {
    pub padding: u32,
    pub allow_rotation: bool,
    /// Packing preference: `0` left-to-right, `1` right-to-left, `2`
    /// top-to-bottom, `3` bottom-to-top.
    pub filling_position: u8,
    /// Maximum atlas size; when `None` the smallest area power-of-two bin is used.
    pub size: Option<(u32, u32)>,
    pub extrude: u32,
    pub trim: bool,
    pub trim_threshold: u8,
    pub rotate: u16,
    pub flip: Flip,
    pub pot: bool,
    /// Decoding workers; `0` uses every available CPU.
    pub jobs: usize,
    /// Keep the input path (normalized) as the manifest `source` instead of its basename.
    pub preserve_names: bool,
    /// Optional explicit manifest source names, one per input path.
    pub names: Option<Vec<String>>,
}

impl Default for BuildOptions {
    fn default() -> Self {
        Self {
            padding: 0,
            allow_rotation: false,
            filling_position: 0,
            size: None,
            extrude: 0,
            trim: false,
            trim_threshold: 0,
            rotate: 0,
            flip: Flip::None,
            pot: false,
            jobs: 1,
            preserve_names: false,
            names: None,
        }
    }
}

/// In-memory atlas image and its manifest, before anything is written.
#[derive(Debug, Clone)]
pub struct BuiltAtlas {
    pub image: RgbaImage,
    pub manifest: AtlasManifest,
}

/// Summary of a written atlas.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CollageResult {
    pub width: u32,
    pub height: u32,
    pub count: usize,
    pub manifest_path: PathBuf,
}

/// Return deterministic image paths from explicit files or a directory.
pub fn discover_images(
    images: Option<&[PathBuf]>,
    directory: Option<&Path>,
    recursive: bool,
) -> Result<Vec<PathBuf>, CoreError> {
    if images.is_some() && directory.is_some() {
        return Err(CoreError::Invalid(
            "use either images or a directory, not both".to_string(),
        ));
    }
    if recursive && directory.is_none() {
        return Err(CoreError::Invalid(
            "recursive discovery requires a directory".to_string(),
        ));
    }
    let mut paths: Vec<PathBuf> = match (images, directory) {
        (Some(items), None) => items.to_vec(),
        (None, Some(root)) => {
            if !root.is_dir() {
                return Err(CoreError::Invalid(format!(
                    "input directory does not exist: {}",
                    root.display()
                )));
            }
            let mut found = Vec::new();
            if recursive {
                collect_recursive(root, &mut found).map_err(|error| CoreError::io(root, error))?;
            } else {
                for entry in fs::read_dir(root).map_err(|error| CoreError::io(root, error))? {
                    let entry = entry.map_err(|error| CoreError::io(root, error))?;
                    let path = entry.path();
                    if path.is_file() && is_supported_extension(&path) {
                        found.push(path);
                    }
                }
            }
            found.sort_by_key(|item| item.to_string_lossy().to_lowercase());
            found
        }
        (None, None) => {
            return Err(CoreError::Invalid(
                "provide images or a directory".to_string(),
            ))
        }
        (Some(_), Some(_)) => unreachable!("mutually exclusive inputs are rejected above"),
    };
    if paths.is_empty() {
        return Err(CoreError::Invalid(format!(
            "no supported images found ({})",
            supported_extension_list()
        )));
    }
    for path in &paths {
        if !path.is_file() {
            return Err(CoreError::Invalid(format!(
                "input file does not exist: {}",
                path.display()
            )));
        }
        if !is_supported_extension(path) {
            let extension = path
                .extension()
                .and_then(|value| value.to_str())
                .map(|value| format!(".{value}"))
                .unwrap_or_default();
            return Err(CoreError::Invalid(format!(
                "unsupported image extension: {extension}"
            )));
        }
    }
    paths.shrink_to_fit();
    Ok(paths)
}

fn collect_recursive(root: &Path, found: &mut Vec<PathBuf>) -> std::io::Result<()> {
    for entry in fs::read_dir(root)? {
        let entry = entry?;
        let file_type = entry.file_type()?;
        let path = entry.path();
        if file_type.is_dir() {
            collect_recursive(&path, found)?;
        } else if file_type.is_file() && is_supported_extension(&path) {
            found.push(path);
        }
    }
    Ok(())
}

/// Parse a `WIDTHxHEIGHT` maximum atlas size.
pub fn parse_size(value: &str) -> Result<(u32, u32), CoreError> {
    let invalid =
        || CoreError::Invalid("size must use WIDTHxHEIGHT, for example 2048x2048".to_string());
    let trimmed = value.trim();
    let separator = trimmed.find(['x', 'X']).ok_or_else(invalid)?;
    let width: u32 = trimmed[..separator].trim().parse().map_err(|_| invalid())?;
    let height: u32 = trimmed[separator + 1..]
        .trim()
        .parse()
        .map_err(|_| invalid())?;
    if width == 0 || height == 0 {
        return Err(CoreError::Invalid(
            "atlas dimensions must be positive".to_string(),
        ));
    }
    Ok((width, height))
}

struct Prepared {
    name: String,
    image: RgbaImage,
    source_size: Size,
    trim: Option<Bounds>,
}

fn source_name(path: &Path, options: &BuildOptions) -> String {
    if options.preserve_names {
        let normalized = path.to_string_lossy().replace('\\', "/");
        if !normalized.is_empty() {
            return normalized;
        }
    } else if let Some(name) = path.file_name() {
        return name.to_string_lossy().into_owned();
    }
    "image.png".to_string()
}

fn prepare(path: &Path, options: &BuildOptions, index: usize) -> Result<Prepared, CoreError> {
    let name = options
        .names
        .as_ref()
        .and_then(|names| names.get(index).cloned())
        .filter(|value| !value.trim().is_empty())
        .unwrap_or_else(|| source_name(path, options));
    prepare_image(name, load_rgba(path)?, options).map_err(|error| match error {
        // Keep the source path in image errors raised while transforming it.
        CoreError::Invalid(message) => CoreError::Invalid(format!("{}: {message}", path.display())),
        other => other,
    })
}

fn prepare_image(
    name: String,
    image: RgbaImage,
    options: &BuildOptions,
) -> Result<Prepared, CoreError> {
    let mut image = image;
    let source_size = Size {
        width: image.width(),
        height: image.height(),
    };
    let mut trim_bounds = None;
    if options.trim {
        match trim_alpha(&image, options.trim_threshold) {
            Ok(Some((trimmed, bounds))) => {
                image = trimmed;
                trim_bounds = Some(bounds);
            }
            Ok(None) => {}
            Err(error) => return Err(error),
        }
    }
    image = flip(image, options.flip.horizontal(), options.flip.vertical());
    image = rotate_clockwise(image, options.rotate);
    Ok(Prepared {
        name,
        image,
        source_size,
        trim: trim_bounds,
    })
}

fn load_sources(paths: &[PathBuf], options: &BuildOptions) -> Result<Vec<Prepared>, CoreError> {
    if options.jobs <= 1 || paths.len() <= 1 {
        return paths
            .iter()
            .enumerate()
            .map(|(index, path)| prepare(path, options, index))
            .collect();
    }
    let pool = rayon::ThreadPoolBuilder::new()
        .num_threads(options.jobs)
        .build()
        .map_err(|error| CoreError::Invalid(format!("cannot start decoding workers: {error}")))?;
    pool.install(|| {
        paths
            .par_iter()
            .enumerate()
            .map(|(index, path)| prepare(path, options, index))
            .collect::<Result<Vec<Prepared>, CoreError>>()
    })
}

/// Copy `source` into `destination` at `(x, y)`, clipping anything outside.
fn blit(destination: &mut RgbaImage, source: &RgbaImage, x: i64, y: i64) {
    let (destination_width, destination_height) = destination.dimensions();
    for (source_x, source_y, pixel) in source.enumerate_pixels() {
        let target_x = x + i64::from(source_x);
        let target_y = y + i64::from(source_y);
        if target_x < 0 || target_y < 0 {
            continue;
        }
        let (target_x, target_y) = (target_x as u32, target_y as u32);
        if target_x < destination_width && target_y < destination_height {
            destination.put_pixel(target_x, target_y, *pixel);
        }
    }
}

fn validate_build_options(options: &BuildOptions) -> Result<(), CoreError> {
    if options.extrude > options.padding {
        return Err(CoreError::Invalid(
            "extrude cannot exceed padding; increase padding".to_string(),
        ));
    }
    if !matches!(options.rotate, 0 | 90 | 180 | 270) {
        return Err(CoreError::Invalid(
            "rotation must be 0, 90, 180, or 270 degrees".to_string(),
        ));
    }
    Ok(())
}

/// Compose sources into an in-memory atlas and manifest without writing.
pub fn build_atlas(
    paths: &[PathBuf],
    atlas_name: &str,
    options: &BuildOptions,
) -> Result<BuiltAtlas, CoreError> {
    validate_build_options(options)?;
    if paths.is_empty() {
        return Err(CoreError::Invalid(
            "at least one input image is required".to_string(),
        ));
    }

    let prepared = load_sources(paths, options)?;
    build_from_prepared(prepared, atlas_name, options)
}

/// Compose already-decoded images into an in-memory atlas.
///
/// `images` pairs a manifest name (recorded as `source`) with the RGBA buffer.
/// Transform and packing options behave exactly as in [`build_atlas`].
pub fn build_atlas_from_images(
    images: Vec<(String, RgbaImage)>,
    atlas_name: &str,
    options: &BuildOptions,
) -> Result<BuiltAtlas, CoreError> {
    validate_build_options(options)?;
    if images.is_empty() {
        return Err(CoreError::Invalid(
            "at least one input image is required".to_string(),
        ));
    }
    let prepared = images
        .into_iter()
        .map(|(name, image)| prepare_image(name, image, options))
        .collect::<Result<Vec<Prepared>, CoreError>>()?;
    build_from_prepared(prepared, atlas_name, options)
}

fn build_from_prepared(
    prepared: Vec<Prepared>,
    atlas_name: &str,
    options: &BuildOptions,
) -> Result<BuiltAtlas, CoreError> {
    let rectangles: Vec<Rectangle> = prepared
        .iter()
        .enumerate()
        .map(|(index, item)| Rectangle {
            id: index + 1,
            width: item.image.width(),
            height: item.image.height(),
        })
        .collect();

    let (placements, bin_width, bin_height) = match options.size {
        Some((width, height)) => (
            pack_rectangles(
                &rectangles,
                width,
                height,
                options.padding,
                options.allow_rotation,
                options.filling_position,
            )?,
            width,
            height,
        ),
        None => pack_auto(
            &rectangles,
            options.padding,
            options.allow_rotation,
            options.filling_position,
        )?,
    };

    let mut atlas_width = placements
        .iter()
        .map(|item| item.x + item.width + options.padding)
        .max()
        .unwrap_or(0)
        .min(bin_width);
    let mut atlas_height = placements
        .iter()
        .map(|item| item.y + item.height + options.padding)
        .max()
        .unwrap_or(0)
        .min(bin_height);
    if options.pot {
        let pot_width = power_of_two_at_least(atlas_width);
        let pot_height = power_of_two_at_least(atlas_height);
        if pot_width > bin_width || pot_height > bin_height {
            return Err(CoreError::Invalid(format!(
                "power-of-two atlas {pot_width}x{pot_height} exceeds the maximum {bin_width}x{bin_height}; increase size"
            )));
        }
        atlas_width = pot_width;
        atlas_height = pot_height;
    }

    let by_id: HashMap<usize, PackedRectangle> =
        placements.iter().map(|item| (item.id, *item)).collect();
    let mut atlas = RgbaImage::new(atlas_width.max(1), atlas_height.max(1));
    let mut elements: Vec<AtlasElement> = Vec::with_capacity(prepared.len());

    for (index, item) in prepared.into_iter().enumerate() {
        let id = index + 1;
        let placement = by_id
            .get(&id)
            .copied()
            .ok_or_else(|| CoreError::Invalid(format!("missing placement for element {id}")))?;
        let mut image = item.image;
        if placement.rotation == 90 {
            image = rotate_clockwise(image, 90);
        }
        let expanded = extrude(&image, options.extrude);
        blit(
            &mut atlas,
            &expanded,
            i64::from(placement.x) - i64::from(options.extrude),
            i64::from(placement.y) - i64::from(options.extrude),
        );
        elements.push(AtlasElement {
            id,
            source: item.name.clone(),
            source_size: item.source_size,
            bounds: Bounds {
                x: placement.x,
                y: placement.y,
                width: placement.width,
                height: placement.height,
            },
            uv: Uv {
                x: f64::from(placement.x) / f64::from(atlas_width),
                y: f64::from(placement.y) / f64::from(atlas_height),
                width: f64::from(placement.width) / f64::from(atlas_width),
                height: f64::from(placement.height) / f64::from(atlas_height),
            },
            rotation: (options.rotate + placement.rotation) % 360,
            flip: options.flip,
            trim: item.trim,
        });
    }

    let manifest = AtlasManifest {
        format: ATLAS_MANIFEST_FORMAT.to_string(),
        version: ATLAS_MANIFEST_VERSION.to_string(),
        kind: "texture-atlas".to_string(),
        atlas: AtlasInfo {
            file: atlas_name.to_string(),
            width: atlas_width,
            height: atlas_height,
            padding: options.padding,
            extrude: options.extrude,
        },
        settings: AtlasSettings {
            filling_position: options.filling_position,
            allow_rotation: options.allow_rotation,
            max_size: Size {
                width: bin_width,
                height: bin_height,
            },
            auto_size: options.size.is_none(),
            trim: options.trim,
            trim_threshold: options.trim_threshold,
            rotate: options.rotate,
            flip: options.flip,
            pot: options.pot,
        },
        elements,
    };

    Ok(BuiltAtlas {
        image: atlas,
        manifest,
    })
}

/// Write an in-memory atlas as PNG plus its sibling JSON manifest.
pub fn write_atlas(built: &BuiltAtlas, output: &Path) -> Result<PathBuf, CoreError> {
    let is_png = output
        .extension()
        .and_then(|value| value.to_str())
        .map(|value| value.eq_ignore_ascii_case("png"))
        .unwrap_or(false);
    if !is_png {
        return Err(CoreError::Invalid(
            "output atlas must use the .png extension".to_string(),
        ));
    }
    if let Some(parent) = output.parent() {
        if !parent.as_os_str().is_empty() {
            fs::create_dir_all(parent).map_err(|error| CoreError::io(output, error))?;
        }
    }
    built
        .image
        .save_with_format(output, ImageFormat::Png)
        .map_err(|error| CoreError::io(output, error))?;
    let manifest_path = output.with_extension("json");
    write_manifest(&built.manifest, &manifest_path)?;
    Ok(manifest_path)
}

/// Compose images into a transparent PNG atlas and write its JSON manifest.
pub fn compose_atlas(
    paths: &[PathBuf],
    output: &Path,
    options: &BuildOptions,
) -> Result<CollageResult, CoreError> {
    let is_png = output
        .extension()
        .and_then(|value| value.to_str())
        .map(|value| value.eq_ignore_ascii_case("png"))
        .unwrap_or(false);
    if !is_png {
        return Err(CoreError::Invalid(
            "output atlas must use the .png extension".to_string(),
        ));
    }
    let resolved_output =
        std::path::absolute(output).map_err(|error| CoreError::io(output, error))?;
    for source in paths {
        let resolved = std::path::absolute(source).map_err(|error| CoreError::io(source, error))?;
        if resolved == resolved_output {
            return Err(CoreError::Invalid(
                "output atlas cannot overwrite an input image".to_string(),
            ));
        }
    }

    let atlas_name = output
        .file_name()
        .map(|name| name.to_string_lossy().into_owned())
        .unwrap_or_else(|| "atlas.png".to_string());
    let built = build_atlas(paths, &atlas_name, options)?;
    let manifest_path = write_atlas(&built, output)?;

    Ok(CollageResult {
        width: built.image.width(),
        height: built.image.height(),
        count: built.manifest.elements.len(),
        manifest_path,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use image::Rgba;

    fn write_fixture(
        directory: &Path,
        name: &str,
        width: u32,
        height: u32,
        opaque: (u32, u32, u32, u32),
    ) {
        let mut image = RgbaImage::new(width, height);
        for (x, y, pixel) in image.enumerate_pixels_mut() {
            if x >= opaque.0 && y >= opaque.1 && x < opaque.2 && y < opaque.3 {
                *pixel = Rgba([200, 40, 30, 255]);
            }
        }
        image
            .save(directory.join(name))
            .expect("fixture is written");
    }

    #[test]
    fn parses_size_with_spaces_and_case_insensitive_separator() {
        assert_eq!(parse_size("2048x1024").unwrap(), (2048, 1024));
        assert_eq!(parse_size(" 64 X 32 ").unwrap(), (64, 32));
        assert!(parse_size("64*32").is_err());
        assert!(parse_size("0x32").is_err());
    }

    #[test]
    fn discovers_directory_images_in_deterministic_order() {
        let directory = tempfile::tempdir().unwrap();
        write_fixture(directory.path(), "b.png", 4, 4, (0, 0, 4, 4));
        write_fixture(directory.path(), "A.png", 4, 4, (0, 0, 4, 4));
        std::fs::write(directory.path().join("notes.txt"), "ignored").unwrap();
        let found = discover_images(None, Some(directory.path()), false).unwrap();
        let names: Vec<String> = found
            .iter()
            .map(|path| path.file_name().unwrap().to_string_lossy().into_owned())
            .collect();
        assert_eq!(names, vec!["A.png", "b.png"]);
    }

    #[test]
    fn composes_atlas_and_manifest() {
        let directory = tempfile::tempdir().unwrap();
        write_fixture(directory.path(), "one.png", 8, 4, (0, 0, 8, 4));
        write_fixture(directory.path(), "two.png", 4, 8, (0, 0, 4, 8));
        let output = directory.path().join("out").join("atlas.png");
        let paths = discover_images(None, Some(directory.path()), false).unwrap();

        let result = compose_atlas(&paths, &output, &BuildOptions::default()).unwrap();

        assert_eq!(result.count, 2);
        // 8x4 and 4x8 pack into the 8x16 candidate, trimmed to the used bounds.
        assert_eq!((result.width, result.height), (8, 12));
        assert!(output.is_file());
        let written: AtlasManifest =
            serde_json::from_str(&std::fs::read_to_string(&result.manifest_path).unwrap()).unwrap();
        assert_eq!(written.format, "uAtlasGen.AtlasManifest");
        assert_eq!(written.version, "1.2");
        assert_eq!((written.atlas.width, written.atlas.height), (8, 12));
        assert_eq!(written.elements.len(), 2);
        assert_eq!(written.elements[0].source, "one.png");
        assert_eq!(
            written.settings.max_size,
            Size {
                width: 8,
                height: 16
            }
        );
        assert!(written.settings.auto_size);
    }

    #[test]
    fn trims_and_records_source_bounds() {
        let directory = tempfile::tempdir().unwrap();
        write_fixture(directory.path(), "padded.png", 8, 8, (2, 2, 6, 6));
        let output = directory.path().join("atlas.png");
        let paths = vec![directory.path().join("padded.png")];
        let options = BuildOptions {
            trim: true,
            padding: 1,
            ..BuildOptions::default()
        };

        let result = compose_atlas(&paths, &output, &options).unwrap();
        let manifest: AtlasManifest =
            serde_json::from_str(&std::fs::read_to_string(&result.manifest_path).unwrap()).unwrap();

        assert_eq!(
            manifest.elements[0].source_size,
            Size {
                width: 8,
                height: 8
            }
        );
        assert_eq!(
            manifest.elements[0].trim,
            Some(Bounds {
                x: 2,
                y: 2,
                width: 4,
                height: 4
            })
        );
        assert_eq!(manifest.elements[0].bounds.width, 4);
        assert_eq!((result.width, result.height), (6, 6));
    }

    #[test]
    fn rejects_extrude_larger_than_padding() {
        let error = build_atlas(
            &[PathBuf::from("missing.png")],
            "atlas.png",
            &BuildOptions {
                padding: 1,
                extrude: 2,
                ..BuildOptions::default()
            },
        )
        .unwrap_err();
        assert!(error.to_string().contains("extrude cannot exceed padding"));
    }

    #[test]
    fn rejects_output_that_overwrites_an_input() {
        let directory = tempfile::tempdir().unwrap();
        write_fixture(directory.path(), "one.png", 4, 4, (0, 0, 4, 4));
        let path = directory.path().join("one.png");
        let error = compose_atlas(std::slice::from_ref(&path), &path, &BuildOptions::default())
            .unwrap_err();
        assert!(error.to_string().contains("cannot overwrite an input"));
    }
}
