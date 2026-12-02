//! Error types shared by the core pipeline.

use std::path::Path;

/// Failures raised while decoding, packing, or composing an atlas.
#[derive(Debug, thiserror::Error)]
pub enum CoreError {
    /// Invalid user input, such as a directory used together with explicit files.
    #[error("{0}")]
    Invalid(String),
    /// A source image could not be decoded.
    #[error("cannot open input image '{path}': {message}")]
    Image { path: String, message: String },
    /// The packer could not place every rectangle.
    #[error("{0}")]
    Packing(#[from] crate::PackingError),
    /// Filesystem failure.
    #[error("{0}")]
    Io(String),
}

impl CoreError {
    pub(crate) fn io(path: &Path, error: impl std::fmt::Display) -> Self {
        Self::Io(format!("{}: {error}", path.display()))
    }
}
