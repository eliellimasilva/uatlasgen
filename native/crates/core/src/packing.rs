//! MaxRects bin packing using the Best Short Side Fit heuristic.
//!
//! This is a direct port of `uatlasgen.core.packing.maxrects`: candidate order,
//! tie-break scoring, free-rectangle splitting, and pruning all match the Python
//! implementation so both implementations produce identical placements.

use std::collections::HashMap;
use std::fmt;

/// An input rectangle with a stable caller-defined identifier.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Rectangle {
    pub id: usize,
    pub width: u32,
    pub height: u32,
}

/// A placed rectangle; coordinates refer to its unpadded image bounds.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct PackedRectangle {
    pub id: usize,
    pub x: u32,
    pub y: u32,
    pub width: u32,
    pub height: u32,
    pub rotation: u16,
}

/// Packing failure with a human-readable cause.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PackingError(pub String);

impl fmt::Display for PackingError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(&self.0)
    }
}

impl std::error::Error for PackingError {}

impl PackingError {
    fn new(message: impl Into<String>) -> Self {
        Self(message.into())
    }
}

#[derive(Debug, Clone, Copy)]
struct Candidate {
    score: [i64; 4],
    free: FreeRectangle,
    width: u32,
    height: u32,
    rotation: u16,
    allocated_width: u32,
    allocated_height: u32,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct FreeRectangle {
    x: u32,
    y: u32,
    width: u32,
    height: u32,
}

fn intersects(first: FreeRectangle, second: FreeRectangle) -> bool {
    !(u64::from(second.x) >= u64::from(first.x) + u64::from(first.width)
        || u64::from(second.x) + u64::from(second.width) <= u64::from(first.x)
        || u64::from(second.y) >= u64::from(first.y) + u64::from(first.height)
        || u64::from(second.y) + u64::from(second.height) <= u64::from(first.y))
}

fn contains(outer: FreeRectangle, inner: FreeRectangle) -> bool {
    inner.x >= outer.x
        && inner.y >= outer.y
        && u64::from(inner.x) + u64::from(inner.width)
            <= u64::from(outer.x) + u64::from(outer.width)
        && u64::from(inner.y) + u64::from(inner.height)
            <= u64::from(outer.y) + u64::from(outer.height)
}

fn split_free_rectangles(
    free_rectangles: &[FreeRectangle],
    used: FreeRectangle,
) -> Vec<FreeRectangle> {
    let mut result = Vec::with_capacity(free_rectangles.len() + 2);
    for free in free_rectangles {
        if !intersects(*free, used) {
            result.push(*free);
            continue;
        }
        if u64::from(used.x) < u64::from(free.x) + u64::from(free.width)
            && u64::from(used.x) + u64::from(used.width) > u64::from(free.x)
        {
            if used.y > free.y && used.y < free.y + free.height {
                result.push(FreeRectangle {
                    x: free.x,
                    y: free.y,
                    width: free.width,
                    height: used.y - free.y,
                });
            }
            if used.y + used.height < free.y + free.height {
                result.push(FreeRectangle {
                    x: free.x,
                    y: used.y + used.height,
                    width: free.width,
                    height: free.y + free.height - (used.y + used.height),
                });
            }
        }
        if used.y < free.y + free.height && used.y + used.height > free.y {
            if used.x > free.x && used.x < free.x + free.width {
                result.push(FreeRectangle {
                    x: free.x,
                    y: free.y,
                    width: used.x - free.x,
                    height: free.height,
                });
            }
            if used.x + used.width < free.x + free.width {
                result.push(FreeRectangle {
                    x: used.x + used.width,
                    y: free.y,
                    width: free.x + free.width - (used.x + used.width),
                    height: free.height,
                });
            }
        }
    }
    result.retain(|item| item.width > 0 && item.height > 0);
    let mut pruned = Vec::with_capacity(result.len());
    for (index, item) in result.iter().enumerate() {
        if result
            .iter()
            .enumerate()
            .any(|(other_index, other)| index != other_index && contains(*other, *item))
        {
            continue;
        }
        pruned.push(*item);
    }
    pruned
}

fn direction_score(x: u32, y: u32, position: u8) -> [i64; 2] {
    match position {
        0 => [i64::from(y), i64::from(x)],
        1 => [i64::from(y), -i64::from(x)],
        2 => [i64::from(x), i64::from(y)],
        _ => [i64::from(x), -i64::from(y)],
    }
}

/// Pack rectangles into a fixed bin or fail if any do not fit.
///
/// Padding is applied on all four sides of each image. Returned coordinates
/// point to the image itself, not the padded allocation. Rotation is clockwise
/// and reported as `90` in [`PackedRectangle::rotation`].
pub fn pack_rectangles(
    rectangles: &[Rectangle],
    bin_width: u32,
    bin_height: u32,
    padding: u32,
    allow_rotation: bool,
    filling_position: u8,
) -> Result<Vec<PackedRectangle>, PackingError> {
    if bin_width == 0 || bin_height == 0 {
        return Err(PackingError::new("bin dimensions must be positive"));
    }
    if filling_position > 3 {
        return Err(PackingError::new("filling_position must be 0, 1, 2, or 3"));
    }
    let mut identifiers: Vec<usize> = rectangles.iter().map(|item| item.id).collect();
    identifiers.sort_unstable();
    identifiers.dedup();
    if identifiers.len() != rectangles.len() {
        return Err(PackingError::new("rectangle identifiers must be unique"));
    }
    let padded = padding.saturating_mul(2);
    for item in rectangles {
        if item.width == 0 || item.height == 0 {
            return Err(PackingError::new("rectangle dimensions must be positive"));
        }
        if item.width + padded > bin_width && (!allow_rotation || item.height + padded > bin_width)
        {
            return Err(PackingError::new(format!(
                "could not fit rectangle {}: wider than the bin",
                item.id
            )));
        }
        if item.height + padded > bin_height
            && (!allow_rotation || item.width + padded > bin_height)
        {
            return Err(PackingError::new(format!(
                "could not fit rectangle {}: taller than the bin",
                item.id
            )));
        }
    }

    let mut free_rectangles = vec![FreeRectangle {
        x: 0,
        y: 0,
        width: bin_width,
        height: bin_height,
    }];
    let mut placements: HashMap<usize, PackedRectangle> = HashMap::with_capacity(rectangles.len());

    let mut ordered: Vec<&Rectangle> = rectangles.iter().collect();
    ordered.sort_by(|left, right| {
        let left_key = (
            left.width.max(left.height),
            u64::from(left.width) * u64::from(left.height),
        );
        let right_key = (
            right.width.max(right.height),
            u64::from(right.width) * u64::from(right.height),
        );
        right_key.cmp(&left_key)
    });

    for item in ordered {
        let mut orientations = vec![(item.width, item.height, 0u16)];
        if allow_rotation && item.width != item.height {
            orientations.push((item.height, item.width, 90));
        }
        let mut best: Option<Candidate> = None;
        for free in &free_rectangles {
            for (width, height, rotation) in &orientations {
                let allocated_width = width + padded;
                let allocated_height = height + padded;
                if allocated_width > free.width || allocated_height > free.height {
                    continue;
                }
                let leftover_width = free.width - allocated_width;
                let leftover_height = free.height - allocated_height;
                let (short_side, long_side) = if leftover_width <= leftover_height {
                    (leftover_width, leftover_height)
                } else {
                    (leftover_height, leftover_width)
                };
                let direction = direction_score(free.x, free.y, filling_position);
                let score = [
                    i64::from(short_side),
                    i64::from(long_side),
                    direction[0],
                    direction[1],
                ];
                // Strict comparison keeps the first candidate on ties, matching
                // Python's `min()` over an ordered candidate list.
                let better = match &best {
                    None => true,
                    Some(candidate) => score < candidate.score,
                };
                if better {
                    best = Some(Candidate {
                        score,
                        free: *free,
                        width: *width,
                        height: *height,
                        rotation: *rotation,
                        allocated_width,
                        allocated_height,
                    });
                }
            }
        }
        let Some(candidate) = best else {
            return Err(PackingError::new(format!(
                "could not fit rectangle {} into {}x{} bin",
                item.id, bin_width, bin_height
            )));
        };
        let used = FreeRectangle {
            x: candidate.free.x,
            y: candidate.free.y,
            width: candidate.allocated_width,
            height: candidate.allocated_height,
        };
        placements.insert(
            item.id,
            PackedRectangle {
                id: item.id,
                x: used.x + padding,
                y: used.y + padding,
                width: candidate.width,
                height: candidate.height,
                rotation: candidate.rotation,
            },
        );
        free_rectangles = split_free_rectangles(&free_rectangles, used);
    }

    Ok(rectangles
        .iter()
        .filter_map(|item| placements.get(&item.id).copied())
        .collect())
}

/// Largest power of two that is greater than or equal to `value` (`value >= 1`).
pub fn power_of_two_at_least(value: u32) -> u32 {
    let mut result = 1u32;
    while result < value {
        result *= 2;
    }
    result
}

/// Max auto-size scan limit, matching the Python implementation.
pub const MAX_AUTO_DIMENSION: u32 = 16384;

/// Find the smallest-area power-of-two bin that fits every rectangle.
pub fn pack_auto(
    rectangles: &[Rectangle],
    padding: u32,
    allow_rotation: bool,
    filling_position: u8,
) -> Result<(Vec<PackedRectangle>, u32, u32), PackingError> {
    if rectangles.is_empty() {
        return Err(PackingError::new("at least one rectangle is required"));
    }
    let padded = padding.saturating_mul(2);
    let total_area: u64 = rectangles
        .iter()
        .map(|item| u64::from(item.width + padded) * u64::from(item.height + padded))
        .sum();
    let min_width = rectangles
        .iter()
        .map(|item| {
            let side = if allow_rotation {
                item.width.min(item.height)
            } else {
                item.width
            };
            side + padded
        })
        .max()
        .unwrap_or(1);
    let min_height = rectangles
        .iter()
        .map(|item| {
            let side = if allow_rotation {
                item.width.min(item.height)
            } else {
                item.height
            };
            side + padded
        })
        .max()
        .unwrap_or(1);

    let mut widths = Vec::new();
    let mut value = power_of_two_at_least(min_width);
    while value <= MAX_AUTO_DIMENSION {
        widths.push(value);
        value *= 2;
    }
    let mut heights = Vec::new();
    let mut value = power_of_two_at_least(min_height);
    while value <= MAX_AUTO_DIMENSION {
        heights.push(value);
        value *= 2;
    }

    let mut candidates = Vec::new();
    for width in &widths {
        for height in &heights {
            let area = u64::from(*width) * u64::from(*height);
            if area >= total_area {
                candidates.push((area, (*width).max(*height), *width, *height));
            }
        }
    }
    candidates.sort_by_key(|left| (left.0, left.1, left.2));

    for (_, _, width, height) in candidates {
        if let Ok(packed) = pack_rectangles(
            rectangles,
            width,
            height,
            padding,
            allow_rotation,
            filling_position,
        ) {
            return Ok((packed, width, height));
        }
    }
    Err(PackingError::new(format!(
        "could not pack images into an automatic atlas up to {MAX_AUTO_DIMENSION}x{MAX_AUTO_DIMENSION}; \
         use size to provide larger limits"
    )))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn rectangles(sizes: &[(u32, u32)]) -> Vec<Rectangle> {
        sizes
            .iter()
            .enumerate()
            .map(|(index, (width, height))| Rectangle {
                id: index + 1,
                width: *width,
                height: *height,
            })
            .collect()
    }

    fn placements(
        sizes: &[(u32, u32)],
        bin: (u32, u32),
        padding: u32,
        rotation: bool,
    ) -> Vec<(usize, u32, u32, u32, u32, u16)> {
        let packed = pack_rectangles(&rectangles(sizes), bin.0, bin.1, padding, rotation, 0)
            .expect("packing succeeds");
        packed
            .into_iter()
            .map(|item| {
                (
                    item.id,
                    item.x,
                    item.y,
                    item.width,
                    item.height,
                    item.rotation,
                )
            })
            .collect()
    }

    #[test]
    fn rejects_duplicate_identifiers() {
        let items = vec![
            Rectangle {
                id: 1,
                width: 4,
                height: 4,
            },
            Rectangle {
                id: 1,
                width: 5,
                height: 5,
            },
        ];
        let error = pack_rectangles(&items, 16, 16, 0, false, 0).unwrap_err();
        assert_eq!(error.to_string(), "rectangle identifiers must be unique");
    }

    #[test]
    fn rejects_rectangles_that_do_not_fit() {
        let error = pack_rectangles(&rectangles(&[(33, 4)]), 32, 32, 0, false, 0).unwrap_err();
        assert!(error.to_string().contains("wider than the bin"));
    }

    #[test]
    fn packs_fixed_bin_deterministically() {
        assert_eq!(
            placements(&[(7, 5), (5, 7), (3, 3)], (16, 16), 0, false),
            vec![(1, 0, 0, 7, 5, 0), (2, 7, 0, 5, 7, 0), (3, 12, 0, 3, 3, 0)]
        );
    }

    #[test]
    fn padding_offsets_placements() {
        assert_eq!(
            placements(&[(4, 4), (4, 4)], (16, 16), 1, false),
            vec![(1, 1, 1, 4, 4, 0), (2, 7, 1, 4, 4, 0)]
        );
    }

    #[test]
    fn rotation_is_used_when_allowed() {
        let packed = pack_rectangles(&rectangles(&[(10, 4)]), 6, 12, 0, true, 0).unwrap();
        assert_eq!(packed[0].width, 4);
        assert_eq!(packed[0].height, 10);
        assert_eq!(packed[0].rotation, 90);
    }

    #[test]
    fn auto_size_picks_the_smallest_power_of_two_bin() {
        let (packed, width, height) =
            pack_auto(&rectangles(&[(30, 30), (30, 30)]), 0, false, 0).unwrap();
        // 32x64 beats 64x32 on the candidate tie-break (smaller width first).
        assert_eq!((width, height), (32, 64));
        assert_eq!(packed.len(), 2);
    }

    #[test]
    fn power_of_two_rounding() {
        assert_eq!(power_of_two_at_least(1), 1);
        assert_eq!(power_of_two_at_least(65), 128);
    }
}
