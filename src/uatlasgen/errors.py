"""Exception hierarchy for uAtlasGen.

The concrete errors subclass the built-in exceptions they historically used, so
existing ``except ValueError``/``except OSError`` handlers keep working while
library callers can catch more specific failures.
"""

from __future__ import annotations


class UatlasgenError(Exception):
    """Base class for all uAtlasGen errors."""


class ManifestError(UatlasgenError, ValueError):
    """Base class for manifest reading and validation failures."""


class ManifestValidationError(ManifestError):
    """Raised when a manifest does not match its JSON Schema."""


class PackingError(UatlasgenError, ValueError):
    """Raised when rectangles cannot be packed into the requested bounds."""


class AtlasError(UatlasgenError, ValueError):
    """Raised for invalid atlas options or composition failures."""


class ImageLoadError(UatlasgenError, OSError):
    """Raised when an image cannot be opened or decoded."""
