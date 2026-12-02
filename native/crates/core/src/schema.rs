//! Manifest loading and JSON Schema validation.
//!
//! The schemas are the ones bundled with the Python package, so both
//! implementations accept exactly the same manifests.

use std::fs;
use std::path::Path;
use std::sync::OnceLock;

use jsonschema::Validator;
use serde_json::Value;

use crate::manifest::ATLAS_MANIFEST_FORMAT;
use crate::CoreError;

const ATLAS_SCHEMA_TEXT: &str =
    include_str!("../../../../src/uatlasgen/schemas/atlas-manifest-1.2.schema.json");
const COMPONENT_SCHEMA_TEXT: &str =
    include_str!("../../../../src/uatlasgen/schemas/component-manifest-1.0.schema.json");

/// Manifest family, detected from the `format` field.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ManifestKind {
    Atlas,
    Component,
}

impl ManifestKind {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Atlas => "atlas",
            Self::Component => "component",
        }
    }

    pub fn parse(value: &str) -> Result<Self, CoreError> {
        match value {
            "atlas" => Ok(Self::Atlas),
            "component" => Ok(Self::Component),
            _ => Err(CoreError::Invalid(format!(
                "unknown manifest kind: {value}"
            ))),
        }
    }
}

fn compile(text: &'static str) -> Validator {
    let schema: Value = serde_json::from_str(text).expect("bundled schema is valid JSON");
    jsonschema::options()
        .build(&schema)
        .expect("bundled schema compiles")
}

fn validator(kind: ManifestKind) -> &'static Validator {
    static ATLAS: OnceLock<Validator> = OnceLock::new();
    static COMPONENT: OnceLock<Validator> = OnceLock::new();
    match kind {
        ManifestKind::Atlas => ATLAS.get_or_init(|| compile(ATLAS_SCHEMA_TEXT)),
        ManifestKind::Component => COMPONENT.get_or_init(|| compile(COMPONENT_SCHEMA_TEXT)),
    }
}

/// Python-style `repr` for the values that can appear in `format`.
fn repr(value: Option<&Value>) -> String {
    match value {
        None => "None".to_string(),
        Some(Value::String(text)) => format!("'{text}'"),
        Some(Value::Null) => "None".to_string(),
        Some(Value::Bool(flag)) => (if *flag { "True" } else { "False" }).to_string(),
        Some(other) => other.to_string(),
    }
}

/// Return the manifest kind from its `format` field.
pub fn detect_manifest_kind(manifest: &Value) -> Result<ManifestKind, CoreError> {
    match manifest.get("format") {
        Some(Value::String(format)) => match format.as_str() {
            "uAtlasGen.AtlasManifest" => Ok(ManifestKind::Atlas),
            "uAtlasGen.ComponentManifest" => Ok(ManifestKind::Component),
            _ => Err(CoreError::Invalid(format!(
                "unsupported or missing manifest format: {}",
                repr(manifest.get("format"))
            ))),
        },
        other => Err(CoreError::Invalid(format!(
            "unsupported or missing manifest format: {}",
            repr(other)
        ))),
    }
}

/// Convert a JSON Pointer like `/elements/0/bounds` to `elements.0.bounds`.
fn location(pointer: &str) -> String {
    if pointer.is_empty() {
        return "<root>".to_string();
    }
    pointer
        .trim_start_matches('/')
        .replace('/', ".")
        .replace("~1", "/")
        .replace("~0", "~")
}

/// Validate a manifest against its schema and return the detected kind.
pub fn validate_manifest(
    manifest: &Value,
    kind: Option<ManifestKind>,
) -> Result<ManifestKind, CoreError> {
    if !manifest.is_object() {
        return Err(CoreError::Invalid(
            "manifest must be a JSON object".to_string(),
        ));
    }
    let detected = match kind {
        None => detect_manifest_kind(manifest)?,
        Some(expected) => {
            let actual = detect_manifest_kind(manifest).map_err(|_| {
                CoreError::Invalid(format!(
                    "manifest format {} is not a {} manifest",
                    repr(manifest.get("format")),
                    expected.as_str()
                ))
            })?;
            if actual != expected {
                return Err(CoreError::Invalid(format!(
                    "manifest format {} is not a {} manifest",
                    repr(manifest.get("format")),
                    expected.as_str()
                )));
            }
            expected
        }
    };

    let mut errors: Vec<(String, String)> = validator(detected)
        .iter_errors(manifest)
        .map(|error| {
            (
                location(&error.instance_path().to_string()),
                error.to_string(),
            )
        })
        .collect();
    if errors.is_empty() {
        return Ok(detected);
    }
    errors.sort_by(|left, right| left.0.cmp(&right.0));
    let mut details: Vec<String> = errors
        .iter()
        .take(5)
        .map(|(path, message)| format!("{path}: {message}"))
        .collect();
    if errors.len() > 5 {
        details.push(format!("... and {} more error(s)", errors.len() - 5));
    }
    Err(CoreError::Invalid(details.join("; ")))
}

/// Read a manifest file as JSON without validating it.
pub fn read_manifest_file(path: &Path) -> Result<Value, CoreError> {
    let text = fs::read_to_string(path).map_err(|error| {
        CoreError::Invalid(format!("cannot read manifest {}: {error}", path.display()))
    })?;
    let value: Value = serde_json::from_str(&text).map_err(|error| {
        CoreError::Invalid(format!("cannot read manifest {}: {error}", path.display()))
    })?;
    if !value.is_object() {
        return Err(CoreError::Invalid(
            "manifest must be a JSON object".to_string(),
        ));
    }
    Ok(value)
}

/// Read and schema-validate a manifest file.
pub fn read_manifest(path: &Path, kind: Option<ManifestKind>) -> Result<Value, CoreError> {
    let manifest = read_manifest_file(path)?;
    validate_manifest(&manifest, kind)?;
    Ok(manifest)
}

/// Structural check of the fields `crop` and `preview` need.
///
/// This is intentionally lighter than schema validation, matching the Python
/// `validate_atlas_structure`.
pub fn validate_atlas_structure(manifest: &Value, require_elements: bool) -> Result<(), CoreError> {
    let invalid = |message: &str| Err(CoreError::Invalid(message.to_string()));
    if !manifest.is_object()
        || manifest.get("format").and_then(Value::as_str) != Some(ATLAS_MANIFEST_FORMAT)
    {
        return invalid("unsupported or invalid atlas manifest");
    }
    let atlas = match manifest.get("atlas") {
        Some(value) if value.is_object() => value,
        _ => return invalid("manifest must contain atlas metadata"),
    };
    let elements = match manifest.get("elements") {
        Some(value) if value.is_array() => value.as_array().expect("validated array"),
        _ => return invalid("manifest must contain an elements list"),
    };
    if require_elements && elements.is_empty() {
        return invalid("manifest must contain a non-empty elements list");
    }
    let dimension = |name: &str| {
        atlas.get(name).and_then(|value| match value {
            Value::Number(number) => number.as_i64(),
            Value::String(text) => text.trim().parse::<i64>().ok(),
            _ => None,
        })
    };
    let (width, height) = match (dimension("width"), dimension("height")) {
        (Some(width), Some(height)) => (width, height),
        _ => return invalid("manifest atlas dimensions are invalid"),
    };
    if width <= 0 || height <= 0 {
        return invalid("manifest atlas dimensions must be positive");
    }
    Ok(())
}

/// Read an atlas manifest and check its structure.
pub fn load_atlas_manifest(path: &Path, require_elements: bool) -> Result<Value, CoreError> {
    let manifest = read_manifest_file(path)?;
    validate_atlas_structure(&manifest, require_elements)?;
    Ok(manifest)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn detects_both_manifest_formats() {
        assert_eq!(
            detect_manifest_kind(&json!({"format": "uAtlasGen.AtlasManifest"})).unwrap(),
            ManifestKind::Atlas
        );
        assert_eq!(
            detect_manifest_kind(&json!({"format": "uAtlasGen.ComponentManifest"})).unwrap(),
            ManifestKind::Component
        );
    }

    #[test]
    fn rejects_missing_or_unknown_format() {
        let error = detect_manifest_kind(&json!({"version": "1.2"})).unwrap_err();
        assert_eq!(
            error.to_string(),
            "unsupported or missing manifest format: None"
        );
        let error = detect_manifest_kind(&json!({"format": "uAtlasGen.Other"})).unwrap_err();
        assert_eq!(
            error.to_string(),
            "unsupported or missing manifest format: 'uAtlasGen.Other'"
        );
    }

    fn atlas_manifest(padding: i64) -> Value {
        json!({
            "format": "uAtlasGen.AtlasManifest",
            "version": "1.2",
            "type": "texture-atlas",
            "atlas": {"file": "atlas.png", "width": 8, "height": 8, "padding": padding, "extrude": 0},
            "settings": {
                "filling_position": 0,
                "allow_rotation": false,
                "max_size": {"width": 8, "height": 8},
                "auto_size": true
            },
            "elements": [{
                "id": 1,
                "source": "a.png",
                "source_size": {"width": 8, "height": 8},
                "bounds": {"x": 0, "y": 0, "width": 8, "height": 8},
                "uv": {"x": 0.0, "y": 0.0, "width": 1.0, "height": 1.0},
                "rotation": 0
            }]
        })
    }

    #[test]
    fn accepts_a_valid_atlas_manifest() {
        assert_eq!(
            validate_manifest(&atlas_manifest(0), None).unwrap(),
            ManifestKind::Atlas
        );
    }

    #[test]
    fn reports_schema_errors_with_locations() {
        let error = validate_manifest(&atlas_manifest(-1), None)
            .unwrap_err()
            .to_string();
        assert!(error.starts_with("atlas.padding: "), "{error}");
    }

    #[test]
    fn rejects_a_component_manifest_expected_as_atlas() {
        let manifest = json!({"format": "uAtlasGen.ComponentManifest"});
        let error = validate_manifest(&manifest, Some(ManifestKind::Atlas))
            .unwrap_err()
            .to_string();
        assert_eq!(
            error,
            "manifest format 'uAtlasGen.ComponentManifest' is not a atlas manifest"
        );
    }
}
