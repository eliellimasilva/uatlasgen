"""JSON Schema loading and manifest validation."""

from __future__ import annotations

import json
from importlib.resources import files
from pathlib import Path
from typing import Any, Optional

from jsonschema import Draft202012Validator

from uatlasgen.core.manifest import read_manifest_file
from uatlasgen.errors import ManifestValidationError

FORMAT_TO_KIND = {
    "uAtlasGen.AtlasManifest": "atlas",
    "uAtlasGen.ComponentManifest": "component",
}
KIND_TO_SCHEMA = {
    "atlas": "atlas-manifest-1.2.schema.json",
    "component": "component-manifest-1.0.schema.json",
}


def load_schema(kind: str) -> dict[str, Any]:
    """Load a bundled JSON Schema by manifest kind (``atlas`` or ``component``)."""
    try:
        filename = KIND_TO_SCHEMA[kind]
    except KeyError as exc:
        raise ValueError("unknown manifest kind: %s" % kind) from exc
    path = files("uatlasgen").joinpath("schemas").joinpath(filename)
    return json.loads(path.read_text(encoding="utf-8"))


def detect_manifest_kind(manifest: dict[str, Any]) -> str:
    """Return the manifest kind from its ``format`` field."""
    value = manifest.get("format")
    if not isinstance(value, str) or value not in FORMAT_TO_KIND:
        raise ManifestValidationError("unsupported or missing manifest format: %r" % (value,))
    return FORMAT_TO_KIND[value]


def validate_manifest(manifest: Any, kind: Optional[str] = None) -> str:
    """Validate a manifest against its schema and return the detected kind."""
    if not isinstance(manifest, dict):
        raise ManifestValidationError("manifest must be a JSON object")
    detected = detect_manifest_kind(manifest) if kind is None else kind
    if detected not in KIND_TO_SCHEMA:
        raise ManifestValidationError("unknown manifest kind: %s" % detected)
    if kind is not None:
        format_value = manifest.get("format")
        expected = FORMAT_TO_KIND.get(format_value) if isinstance(format_value, str) else None
        if expected != kind:
            raise ManifestValidationError("manifest format %r is not a %s manifest" % (format_value, kind))
    validator = Draft202012Validator(load_schema(detected))
    errors = sorted(validator.iter_errors(manifest), key=lambda error: list(error.path))
    if errors:
        details = []
        for error in errors[:5]:
            location = ".".join(str(part) for part in error.path) or "<root>"
            details.append("%s: %s" % (location, error.message))
        if len(errors) > 5:
            details.append("... and %d more error(s)" % (len(errors) - 5))
        raise ManifestValidationError("; ".join(details))
    return detected


def read_manifest(path: str | Path, kind: Optional[str] = None) -> dict[str, Any]:
    """Read and validate a manifest file."""
    try:
        data = read_manifest_file(path)
    except ValueError as exc:
        raise ManifestValidationError(str(exc)) from exc
    validate_manifest(data, kind)
    return data
