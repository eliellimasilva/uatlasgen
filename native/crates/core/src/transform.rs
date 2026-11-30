//! Pixel transforms applied before packing.
//!
//! Order matches the Python pipeline: trim, flip, forced rotation, then the
//! optional packing rotation.

use image::imageops;
use image::RgbaImage;

use crate::Bounds;
use crate::CoreError;

/// Remove fully transparent borders, returning the trimmed image and the
/// opaque rectangle in source coordinates.
///
/// Returns `Ok(None)` when the image has no border to remove.
pub fn trim_alpha(
    image: &RgbaImage,
    threshold: u8,
) -> Result<Option<(RgbaImage, Bounds)>, CoreError> {
    let (width, height) = image.dimensions();
    let mut min_x = u32::MAX;
    let mut min_y = u32::MAX;
    let mut max_x = 0u32;
    let mut max_y = 0u32;
    for (x, y, pixel) in image.enumerate_pixels() {
        if pixel[3] > threshold {
            min_x = min_x.min(x);
            min_y = min_y.min(y);
            max_x = max_x.max(x);
            max_y = max_y.max(y);
        }
    }
    if min_x == u32::MAX {
        return Err(CoreError::Invalid(
            "image has no visible pixels after applying the trim threshold".to_string(),
        ));
    }
    let bounds = Bounds {
        x: min_x,
        y: min_y,
        width: max_x - min_x + 1,
        height: max_y - min_y + 1,
    };
    if bounds.x == 0 && bounds.y == 0 && bounds.width == width && bounds.height == height {
        return Ok(None);
    }
    let cropped =
        imageops::crop_imm(image, bounds.x, bounds.y, bounds.width, bounds.height).to_image();
    Ok(Some((cropped, bounds)))
}

/// Flip a buffer horizontally, vertically, or both.
pub fn flip(image: RgbaImage, horizontal: bool, vertical: bool) -> RgbaImage {
    let mut result = image;
    if horizontal {
        result = imageops::flip_horizontal(&result);
    }
    if vertical {
        result = imageops::flip_vertical(&result);
    }
    result
}

/// Rotate a buffer clockwise by 0, 90, 180, or 270 degrees.
pub fn rotate_clockwise(image: RgbaImage, degrees: u16) -> RgbaImage {
    match degrees % 360 {
        90 => imageops::rotate90(&image),
        180 => imageops::rotate180(&image),
        270 => imageops::rotate270(&image),
        _ => image,
    }
}

/// Expand a buffer by replicating its edge pixels into `amount` pixels of padding.
pub fn extrude(image: &RgbaImage, amount: u32) -> RgbaImage {
    if amount == 0 {
        return image.clone();
    }
    let (width, height) = image.dimensions();
    let mut expanded = RgbaImage::new(width + 2 * amount, height + 2 * amount);
    for (x, y, pixel) in expanded.enumerate_pixels_mut() {
        let source_x = x.saturating_sub(amount).min(width - 1);
        let source_y = y.saturating_sub(amount).min(height - 1);
        *pixel = *image.get_pixel(source_x, source_y);
    }
    expanded
}

#[cfg(test)]
mod tests {
    use super::*;
    use image::Rgba;

    fn sample() -> RgbaImage {
        // 3x3 with a single opaque pixel in the middle and a distinct corner.
        let mut image = RgbaImage::new(3, 3);
        image.put_pixel(1, 1, Rgba([10, 20, 30, 255]));
        image.put_pixel(0, 0, Rgba([1, 2, 3, 255]));
        image
    }

    #[test]
    fn trim_reports_source_offsets() {
        let (trimmed, bounds) = trim_alpha(&sample(), 0).unwrap().unwrap();
        assert_eq!((trimmed.width(), trimmed.height()), (2, 2));
        assert_eq!(
            (bounds.x, bounds.y, bounds.width, bounds.height),
            (0, 0, 2, 2)
        );
    }

    #[test]
    fn trim_rejects_fully_transparent_images() {
        let error = trim_alpha(&RgbaImage::new(4, 4), 0).unwrap_err();
        assert!(error.to_string().contains("no visible pixels"));
    }

    #[test]
    fn trim_returns_none_without_borders() {
        assert!(
            trim_alpha(&RgbaImage::from_pixel(2, 2, Rgba([0, 0, 0, 255])), 0)
                .unwrap()
                .is_none()
        );
    }

    #[test]
    fn rotate_swaps_dimensions() {
        let wide = RgbaImage::new(4, 2);
        let rotated = rotate_clockwise(wide, 90);
        assert_eq!((rotated.width(), rotated.height()), (2, 4));
    }

    #[test]
    fn extrude_replicates_edges_and_corners() {
        let mut image = RgbaImage::new(2, 2);
        image.put_pixel(0, 0, Rgba([1, 1, 1, 255]));
        image.put_pixel(1, 0, Rgba([2, 2, 2, 255]));
        image.put_pixel(0, 1, Rgba([3, 3, 3, 255]));
        image.put_pixel(1, 1, Rgba([4, 4, 4, 255]));

        let expanded = extrude(&image, 1);

        assert_eq!(expanded.dimensions(), (4, 4));
        assert_eq!(*expanded.get_pixel(0, 0), Rgba([1, 1, 1, 255]));
        assert_eq!(*expanded.get_pixel(3, 0), Rgba([2, 2, 2, 255]));
        assert_eq!(*expanded.get_pixel(0, 3), Rgba([3, 3, 3, 255]));
        assert_eq!(*expanded.get_pixel(3, 3), Rgba([4, 4, 4, 255]));
        assert_eq!(*expanded.get_pixel(2, 2), Rgba([4, 4, 4, 255]));
    }
}
