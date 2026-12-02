//! Export atlas manifests to game-engine metadata formats.

use std::collections::HashMap;
use std::fs;
use std::path::{Path, PathBuf};

use serde_json::{json, Map, Value};

use crate::extraction::source_basename;
use crate::manifest::{AtlasManifest, Bounds, Size};
use crate::schema::{read_manifest, ManifestKind};
use crate::CoreError;

/// Formats written by `export` in the order used by `--format all`.
pub const EXPORT_FORMATS: [&str; 4] = ["texturepacker", "godot", "libgdx", "unity"];

struct Frame {
    bounds: Bounds,
    trim: Bounds,
    source_size: Size,
    rotation: u16,
    flip: String,
    trimmed: bool,
}

impl Frame {
    fn of(element: &crate::AtlasElement) -> Self {
        Self {
            bounds: element.bounds,
            trim: element.trim.unwrap_or(Bounds {
                x: 0,
                y: 0,
                width: element.source_size.width,
                height: element.source_size.height,
            }),
            source_size: element.source_size,
            rotation: element.rotation,
            flip: element.flip.as_str().to_string(),
            trimmed: element.trim.is_some(),
        }
    }

    fn frame_json(&self) -> Value {
        json!({
            "x": self.bounds.x,
            "y": self.bounds.y,
            "w": self.bounds.width,
            "h": self.bounds.height,
        })
    }

    fn sprite_source_size(&self) -> Value {
        json!({
            "x": self.trim.x,
            "y": self.trim.y,
            "w": self.trim.width,
            "h": self.trim.height,
        })
    }

    fn source_size(&self) -> Value {
        json!({"w": self.source_size.width, "h": self.source_size.height})
    }

    fn pivot() -> Value {
        json!({"x": 0.5, "y": 0.5})
    }

    fn rotated(&self) -> bool {
        matches!(self.rotation, 90 | 270)
    }

    fn extra(&self) -> Value {
        json!({"rotation": self.rotation, "flip": self.flip})
    }
}

/// Derive unique output names from element sources, matching the Python rules.
fn unique_names(manifest: &AtlasManifest, keep_extension: bool) -> HashMap<usize, String> {
    let mut names = HashMap::new();
    let mut used: Vec<String> = Vec::new();
    for element in &manifest.elements {
        let filename = source_basename(&element.source);
        let path = Path::new(&filename);
        let stem = path
            .file_stem()
            .map(|value| value.to_string_lossy().into_owned())
            .unwrap_or_default();
        let suffix = if keep_extension {
            path.extension()
                .map(|value| format!(".{}", value.to_string_lossy()))
                .unwrap_or_default()
        } else {
            String::new()
        };
        let mut candidate = format!("{stem}{suffix}");
        if used.contains(&candidate.to_lowercase()) {
            candidate = format!("{stem}_{}{suffix}", element.id);
        }
        used.push(candidate.to_lowercase());
        names.insert(element.id, candidate);
    }
    names
}

fn name_of(names: &HashMap<usize, String>, id: usize) -> String {
    names.get(&id).cloned().unwrap_or_default()
}

fn texturepacker(manifest: &AtlasManifest) -> Value {
    let names = unique_names(manifest, true);
    let mut frames = Map::new();
    for element in &manifest.elements {
        let frame = Frame::of(element);
        frames.insert(
            name_of(&names, element.id),
            json!({
                "frame": frame.frame_json(),
                "rotated": frame.rotated(),
                "trimmed": frame.trimmed,
                "spriteSourceSize": frame.sprite_source_size(),
                "sourceSize": frame.source_size(),
                "pivot": Frame::pivot(),
                "uAtlasGen": frame.extra(),
            }),
        );
    }
    json!({
        "frames": Value::Object(frames),
        "meta": {
            "image": manifest.atlas.file,
            "size": {"w": manifest.atlas.width, "h": manifest.atlas.height},
            "scale": "1",
            "format": "RGBA8888",
            "app": "uAtlasGen",
            "version": manifest.version,
        },
    })
}

fn godot(manifest: &AtlasManifest) -> Value {
    let names = unique_names(manifest, true);
    let mut frames = Vec::with_capacity(manifest.elements.len());
    for element in &manifest.elements {
        let frame = Frame::of(element);
        frames.push(json!({
            "filename": name_of(&names, element.id),
            "frame": frame.frame_json(),
            "rotated": frame.rotated(),
            "trimmed": frame.trimmed,
            "spriteSourceSize": frame.sprite_source_size(),
            "sourceSize": frame.source_size(),
            "pivot": Frame::pivot(),
            "uAtlasGen": frame.extra(),
        }));
    }
    json!({
        "frames": frames,
        "meta": {
            "image": manifest.atlas.file,
            "size": {"w": manifest.atlas.width, "h": manifest.atlas.height},
            "scale": "1",
            "format": "RGBA8888",
            "app": "uAtlasGen",
            "version": manifest.version,
        },
    })
}

fn libgdx(manifest: &AtlasManifest) -> String {
    let names = unique_names(manifest, false);
    let mut lines = vec![
        manifest.atlas.file.clone(),
        format!("size: {}, {}", manifest.atlas.width, manifest.atlas.height),
        "format: RGBA8888".to_string(),
        "filter: Linear, Linear".to_string(),
        "repeat: none".to_string(),
    ];
    for element in &manifest.elements {
        let frame = Frame::of(element);
        lines.push(name_of(&names, element.id));
        lines.push(format!("  rotate: {}", frame.rotation));
        lines.push(format!("  xy: {}, {}", frame.bounds.x, frame.bounds.y));
        lines.push(format!(
            "  size: {}, {}",
            frame.bounds.width, frame.bounds.height
        ));
        lines.push(format!(
            "  orig: {}, {}",
            frame.source_size.width, frame.source_size.height
        ));
        lines.push(format!("  offset: {}, {}", frame.trim.x, frame.trim.y));
        lines.push("  index: -1".to_string());
        if frame.flip != "none" {
            lines.push(format!("  uatlasgen_flip: {}", frame.flip));
        }
    }
    format!("{}\n", lines.join("\n"))
}

fn unity(manifest: &AtlasManifest) -> Value {
    let names = unique_names(manifest, true);
    let mut sprites = Vec::with_capacity(manifest.elements.len());
    for element in &manifest.elements {
        let frame = Frame::of(element);
        sprites.push(json!({
            "name": name_of(&names, element.id),
            "rect": {
                "x": frame.bounds.x,
                "y": frame.bounds.y,
                "width": frame.bounds.width,
                "height": frame.bounds.height,
            },
            "pivot": Frame::pivot(),
            "alignment": 0,
            "border": {"left": 0, "bottom": 0, "right": 0, "top": 0},
            "sourceSize": {
                "width": frame.source_size.width,
                "height": frame.source_size.height,
            },
            "trim": {
                "x": frame.trim.x,
                "y": frame.trim.y,
                "width": frame.trim.width,
                "height": frame.trim.height,
            },
            "rotation": frame.rotation,
            "flip": frame.flip,
        }));
    }
    json!({
        "texture": manifest.atlas.file,
        "textureSize": {"width": manifest.atlas.width, "height": manifest.atlas.height},
        "pixelsPerUnit": 100,
        "sprites": sprites,
    })
}

fn json_file(value: &Value) -> String {
    format!(
        "{}\n",
        serde_json::to_string_pretty(value).expect("exported metadata is serializable")
    )
}

/// Write one or more engine metadata files and return their paths.
pub fn export_manifest(
    manifest_path: &Path,
    formats: &[String],
    output_dir: &Path,
) -> Result<Vec<PathBuf>, CoreError> {
    let value = read_manifest(manifest_path, Some(ManifestKind::Atlas))?;
    let manifest: AtlasManifest = serde_json::from_value(value)
        .map_err(|error| CoreError::Invalid(format!("invalid atlas manifest: {error}")))?;
    fs::create_dir_all(output_dir).map_err(|error| CoreError::io(output_dir, error))?;
    let stem = Path::new(&manifest.atlas.file)
        .file_stem()
        .map(|value| value.to_string_lossy().into_owned())
        .unwrap_or_default();

    let mut outputs = Vec::with_capacity(formats.len());
    for format in formats {
        let path = match format.as_str() {
            "texturepacker" => {
                let path = output_dir.join(format!("{stem}.texturepacker.json"));
                let text = json_file(&texturepacker(&manifest));
                fs::write(&path, text).map_err(|error| CoreError::io(&path, error))?;
                path
            }
            "godot" => {
                let path = output_dir.join(format!("{stem}.tpsheet"));
                let text = json_file(&godot(&manifest));
                fs::write(&path, text).map_err(|error| CoreError::io(&path, error))?;
                path
            }
            "libgdx" => {
                let path = output_dir.join(format!("{stem}.atlas"));
                fs::write(&path, libgdx(&manifest)).map_err(|error| CoreError::io(&path, error))?;
                path
            }
            "unity" => {
                let path = output_dir.join(format!("{stem}.unity.json"));
                let text = json_file(&unity(&manifest));
                fs::write(&path, text).map_err(|error| CoreError::io(&path, error))?;
                path
            }
            other => {
                return Err(CoreError::Invalid(format!(
                    "unknown export format: {other}"
                )))
            }
        };
        outputs.push(path);
    }
    Ok(outputs)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::manifest::{AtlasElement, AtlasInfo, AtlasSettings, Flip, Uv};

    fn fixture(directory: &Path) -> PathBuf {
        let manifest = AtlasManifest {
            format: "uAtlasGen.AtlasManifest".to_string(),
            version: "1.2".to_string(),
            kind: "texture-atlas".to_string(),
            atlas: AtlasInfo {
                file: "atlas.png".to_string(),
                width: 16,
                height: 8,
                padding: 0,
                extrude: 0,
            },
            settings: AtlasSettings {
                filling_position: 0,
                allow_rotation: false,
                max_size: Size {
                    width: 16,
                    height: 8,
                },
                auto_size: true,
                trim: true,
                trim_threshold: 0,
                rotate: 0,
                flip: Flip::None,
                pot: false,
            },
            elements: vec![
                AtlasElement {
                    id: 1,
                    source: "sprites/hero.png".to_string(),
                    source_size: Size {
                        width: 8,
                        height: 8,
                    },
                    bounds: Bounds {
                        x: 0,
                        y: 0,
                        width: 6,
                        height: 8,
                    },
                    uv: Uv {
                        x: 0.0,
                        y: 0.0,
                        width: 0.375,
                        height: 1.0,
                    },
                    rotation: 90,
                    flip: Flip::Horizontal,
                    trim: Some(Bounds {
                        x: 1,
                        y: 0,
                        width: 6,
                        height: 8,
                    }),
                },
                AtlasElement {
                    id: 2,
                    source: "hero.png".to_string(),
                    source_size: Size {
                        width: 4,
                        height: 4,
                    },
                    bounds: Bounds {
                        x: 8,
                        y: 0,
                        width: 4,
                        height: 4,
                    },
                    uv: Uv {
                        x: 0.5,
                        y: 0.0,
                        width: 0.25,
                        height: 0.5,
                    },
                    rotation: 0,
                    flip: Flip::None,
                    trim: None,
                },
            ],
        };
        let path = directory.join("atlas.json");
        fs::write(&path, manifest.to_json().unwrap()).unwrap();
        path
    }

    #[test]
    fn writes_every_format() {
        let directory = tempfile::tempdir().unwrap();
        let manifest = fixture(directory.path());
        let formats: Vec<String> = EXPORT_FORMATS.iter().map(|name| name.to_string()).collect();
        let outputs =
            export_manifest(&manifest, &formats, &directory.path().join("exports")).unwrap();

        assert_eq!(outputs.len(), 4);
        assert!(outputs[0].ends_with("atlas.texturepacker.json"));
        assert!(outputs[1].ends_with("atlas.tpsheet"));
        assert!(outputs[2].ends_with("atlas.atlas"));
        assert!(outputs[3].ends_with("atlas.unity.json"));

        let texturepacker: Value =
            serde_json::from_str(&fs::read_to_string(&outputs[0]).unwrap()).unwrap();
        assert_eq!(texturepacker["meta"]["image"], "atlas.png");
        assert_eq!(texturepacker["frames"]["hero.png"]["rotated"], true);
        assert_eq!(texturepacker["frames"]["hero.png"]["trimmed"], true);
        // The duplicate basename gains the element id.
        assert_eq!(texturepacker["frames"]["hero_2.png"]["rotated"], false);

        let libgdx = fs::read_to_string(&outputs[2]).unwrap();
        assert!(libgdx.starts_with("atlas.png\nsize: 16, 8\n"));
        assert!(libgdx.contains("  uatlasgen_flip: horizontal\n"));
        assert!(libgdx.contains("hero_2\n"));
    }

    #[test]
    fn rejects_unknown_formats() {
        let directory = tempfile::tempdir().unwrap();
        let manifest = fixture(directory.path());
        let error = export_manifest(
            &manifest,
            &["unknown".to_string()],
            &directory.path().join("exports"),
        )
        .unwrap_err();
        assert!(error.to_string().contains("unknown export format"));
    }
}
