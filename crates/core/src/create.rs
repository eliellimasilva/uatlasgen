//! Color-map generation: the library behind the `create` command.

use std::fs;
use std::path::{Path, PathBuf};

use image::{Rgba, RgbaImage};

use crate::components::{
    component_colors, detect_components, hex_color, parse_background, trim_edges,
};
use crate::decode::load_rgba;
use crate::manifest::{
    write_component_manifest, ComponentEntry, ComponentManifest, ComponentSettings, Size,
    COMPONENT_MANIFEST_FORMAT, COMPONENT_MANIFEST_VERSION,
};
use crate::CoreError;

/// Element identification mode.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum ComponentMode {
    /// Connected regions as they appear in the source alpha channel.
    #[default]
    Connected,
    /// Regions eroded by `edge_trim` pixels before they are mapped.
    EdgeTrim,
}

impl ComponentMode {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Connected => "connected",
            Self::EdgeTrim => "edge-trim",
        }
    }

    pub fn parse(value: &str) -> Result<Self, CoreError> {
        match value {
            "connected" => Ok(Self::Connected),
            "edge-trim" => Ok(Self::EdgeTrim),
            _ => Err(CoreError::Invalid(
                "mode must be one of: connected, edge-trim".to_string(),
            )),
        }
    }
}

/// Options for `create`, mirroring the Python keyword arguments.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CreateOptions {
    pub threshold: u8,
    pub connectivity: u8,
    pub background: Option<String>,
    pub mode: ComponentMode,
    pub edge_trim: u32,
}

impl Default for CreateOptions {
    fn default() -> Self {
        Self {
            threshold: 0,
            connectivity: 8,
            background: None,
            mode: ComponentMode::Connected,
            edge_trim: 1,
        }
    }
}

/// Color map, manifest, and detected components.
#[derive(Debug, Clone)]
pub struct ComponentMap {
    pub image: RgbaImage,
    pub manifest: ComponentManifest,
}

impl ComponentMap {
    pub fn width(&self) -> u32 {
        self.image.width()
    }

    pub fn height(&self) -> u32 {
        self.image.height()
    }

    pub fn count(&self) -> usize {
        self.manifest.components.len()
    }
}

fn normalize_background(value: &str) -> String {
    let stripped = value.strip_prefix('#').unwrap_or(value);
    format!("#{}", stripped.to_uppercase())
}

/// Detect components and build the color map in memory.
pub fn create_component_map(
    path: &Path,
    options: &CreateOptions,
) -> Result<ComponentMap, CoreError> {
    if options.connectivity != 4 && options.connectivity != 8 {
        return Err(CoreError::Invalid(
            "connectivity must be 4 or 8".to_string(),
        ));
    }
    if options.mode == ComponentMode::EdgeTrim && options.edge_trim < 1 {
        return Err(CoreError::Invalid(
            "edge_trim must be at least 1 in edge-trim mode".to_string(),
        ));
    }
    let fill = match &options.background {
        Some(value) => parse_background(value).map_err(CoreError::Invalid)?,
        None => [0, 0, 0, 0],
    };

    let source = load_rgba(path)?;
    let width = source.width() as usize;
    let height = source.height() as usize;
    let mut alpha: Vec<u8> = source.pixels().map(|pixel| pixel[3]).collect();

    let edge_trimmed = options.mode == ComponentMode::EdgeTrim;
    let detection_threshold = if edge_trimmed {
        alpha = trim_edges(
            &alpha,
            width,
            height,
            options.threshold,
            options.connectivity,
            options.edge_trim,
        );
        0
    } else {
        options.threshold
    };
    let detection = detect_components(
        &alpha,
        width,
        height,
        detection_threshold,
        options.connectivity,
    );
    let colors = component_colors(&detection.components, [fill[0], fill[1], fill[2]]);

    let mut image = RgbaImage::from_pixel(width as u32, height as u32, Rgba(fill));
    for (index, label) in detection.labels.iter().enumerate() {
        if *label == 0 {
            continue;
        }
        let color = colors[*label as usize - 1];
        let (x, y) = ((index % width) as u32, (index / width) as u32);
        let alpha_value = source.get_pixel(x, y)[3];
        image.put_pixel(x, y, Rgba([color[0], color[1], color[2], alpha_value]));
    }

    let source_name = path
        .file_name()
        .map(|name| name.to_string_lossy().into_owned())
        .unwrap_or_else(|| "image".to_string());
    let manifest = ComponentManifest {
        format: COMPONENT_MANIFEST_FORMAT.to_string(),
        version: COMPONENT_MANIFEST_VERSION.to_string(),
        source: source_name,
        color_map: "color_map.png".to_string(),
        image: Size {
            width: width as u32,
            height: height as u32,
        },
        settings: ComponentSettings {
            threshold: options.threshold,
            connectivity: options.connectivity,
            background: options.background.as_deref().map(normalize_background),
            mode: options.mode.as_str().to_string(),
            edge_trim: if edge_trimmed { options.edge_trim } else { 0 },
        },
        components: detection
            .components
            .iter()
            .zip(colors.iter())
            .map(|(component, color)| ComponentEntry {
                id: component.id,
                color: hex_color(*color),
                bounds: crate::Bounds {
                    x: component.x,
                    y: component.y,
                    width: component.width,
                    height: component.height,
                },
                pixels: component.pixels,
            })
            .collect(),
    };

    Ok(ComponentMap { image, manifest })
}

/// Write the color map and its manifest, returning the manifest path.
///
/// The manifest records the color-map basename, matching the Python `save()`.
pub fn write_component_map(
    result: &mut ComponentMap,
    output: &Path,
    manifest_path: Option<&Path>,
) -> Result<PathBuf, CoreError> {
    let destination = manifest_path
        .map(Path::to_path_buf)
        .unwrap_or_else(|| output.with_extension("json"));
    if let Some(parent) = output.parent() {
        if !parent.as_os_str().is_empty() {
            fs::create_dir_all(parent).map_err(|error| CoreError::io(output, error))?;
        }
    }
    result
        .image
        .save(output)
        .map_err(|error| CoreError::Io(format!("{error}")))?;
    if let Some(name) = output.file_name() {
        result.manifest.color_map = name.to_string_lossy().into_owned();
    }
    write_component_manifest(&result.manifest, &destination)?;
    Ok(destination)
}

#[cfg(test)]
mod tests {
    use super::*;
    use image::Rgba;

    fn write_source(directory: &Path, name: &str) -> PathBuf {
        let path = directory.join(name);
        let mut image = RgbaImage::new(9, 9);
        for y in 2..7 {
            for x in 2..7 {
                image.put_pixel(x, y, Rgba([10, 200, 30, 255]));
            }
        }
        image.save(&path).expect("source image is written");
        path
    }

    #[test]
    fn creates_one_component_with_manifest() {
        let directory = tempfile::tempdir().unwrap();
        let source = write_source(directory.path(), "blocks.png");
        let result = create_component_map(&source, &CreateOptions::default()).unwrap();

        assert_eq!(result.count(), 1);
        assert_eq!((result.width(), result.height()), (9, 9));
        assert_eq!(result.manifest.components[0].bounds.x, 2);
        assert_eq!(result.manifest.components[0].pixels, 25);
        assert_eq!(result.manifest.settings.mode, "connected");
        assert_eq!(result.manifest.settings.edge_trim, 0);
        assert_eq!(result.manifest.settings.background, None);
        assert_eq!(result.image.get_pixel(2, 2), &Rgba([0x24, 0x60, 0xF2, 255]));
        assert_eq!(result.image.get_pixel(0, 0), &Rgba([0, 0, 0, 0]));
    }

    #[test]
    fn edge_trim_shrinks_bounds_and_records_settings() {
        let directory = tempfile::tempdir().unwrap();
        let source = write_source(directory.path(), "blocks.png");
        let options = CreateOptions {
            mode: ComponentMode::EdgeTrim,
            edge_trim: 1,
            ..CreateOptions::default()
        };
        let result = create_component_map(&source, &options).unwrap();

        assert_eq!(result.manifest.components[0].bounds.x, 3);
        assert_eq!(result.manifest.components[0].bounds.width, 3);
        assert_eq!(result.manifest.components[0].pixels, 9);
        assert_eq!(result.manifest.settings.mode, "edge-trim");
        assert_eq!(result.manifest.settings.edge_trim, 1);
        assert_eq!(result.image.get_pixel(3, 3)[3], 255);
        assert_eq!(result.image.get_pixel(2, 2)[3], 0);
    }

    #[test]
    fn rejects_edge_trim_below_one() {
        let directory = tempfile::tempdir().unwrap();
        let source = write_source(directory.path(), "blocks.png");
        let options = CreateOptions {
            mode: ComponentMode::EdgeTrim,
            edge_trim: 0,
            ..CreateOptions::default()
        };
        let error = create_component_map(&source, &options).unwrap_err();
        assert!(error.to_string().contains("at least 1"));
    }

    #[test]
    fn writes_color_map_and_manifest() {
        let directory = tempfile::tempdir().unwrap();
        let source = write_source(directory.path(), "blocks.png");
        let mut result = create_component_map(&source, &CreateOptions::default()).unwrap();
        let output = directory.path().join("out").join("map.png");

        let manifest_path = write_component_map(&mut result, &output, None).unwrap();

        assert!(output.is_file());
        assert_eq!(manifest_path, output.with_extension("json"));
        let written: ComponentManifest =
            serde_json::from_str(&std::fs::read_to_string(&manifest_path).unwrap()).unwrap();
        assert_eq!(written.color_map, "map.png");
        assert_eq!(written.source, "blocks.png");
        assert_eq!(written.components.len(), 1);
    }
}
