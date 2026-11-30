//! Connected-component detection and color-map generation.
//!
//! This mirrors `uatlasgen.core.components` and `uatlasgen.imaging.colormap`:
//! components are discovered in scan order, `edge_trim` erodes each region with
//! the image border treated as background, and identifier colors come from a
//! golden-ratio hue sequence with the same rounding as Python's `round()`.

use std::collections::{HashSet, VecDeque};

/// A detected region and its bounding box in source coordinates.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Component {
    pub id: usize,
    pub x: u32,
    pub y: u32,
    pub width: u32,
    pub height: u32,
    pub pixels: usize,
}

/// Components plus the per-pixel label map (`0` means background).
#[derive(Debug, Clone)]
pub struct Detection {
    pub components: Vec<Component>,
    pub labels: Vec<u32>,
}

fn for_each_neighbor(
    current: usize,
    width: usize,
    height: usize,
    connectivity: u8,
    mut visit: impl FnMut(usize),
) {
    let x = current % width;
    let y = current / width;
    if x > 0 {
        visit(current - 1);
    }
    if x + 1 < width {
        visit(current + 1);
    }
    if y > 0 {
        visit(current - width);
    }
    if y + 1 < height {
        visit(current + width);
    }
    if connectivity == 8 {
        if x > 0 && y > 0 {
            visit(current - width - 1);
        }
        if x + 1 < width && y > 0 {
            visit(current - width + 1);
        }
        if x > 0 && y + 1 < height {
            visit(current + width - 1);
        }
        if x + 1 < width && y + 1 < height {
            visit(current + width + 1);
        }
    }
}

fn mark_border(index: usize, distance: &mut [u32], queue: &mut VecDeque<usize>) {
    if distance[index] != 0 {
        distance[index] = 1;
        queue.push_back(index);
    }
}

/// Erode foreground by `amount` pixels using a multi-source BFS.
///
/// Distances are steps to the nearest background pixel, with the area outside
/// the image counted as background. Pixels farther than `amount` survive.
pub fn trim_edges(
    alpha: &[u8],
    width: usize,
    height: usize,
    threshold: u8,
    connectivity: u8,
    amount: u32,
) -> Vec<u8> {
    let total = width * height;
    let limit = amount + 1;
    let mut distance = vec![limit; total];
    let mut queue: VecDeque<usize> = VecDeque::new();
    for (index, value) in alpha.iter().enumerate() {
        if *value <= threshold {
            distance[index] = 0;
            queue.push_back(index);
        }
    }
    for x in 0..width {
        mark_border(x, &mut distance, &mut queue);
        if height > 1 {
            mark_border((height - 1) * width + x, &mut distance, &mut queue);
        }
    }
    for y in 1..height.saturating_sub(1) {
        mark_border(y * width, &mut distance, &mut queue);
        if width > 1 {
            mark_border(y * width + width - 1, &mut distance, &mut queue);
        }
    }
    while let Some(current) = queue.pop_front() {
        let next_distance = distance[current] + 1;
        if next_distance > amount {
            continue;
        }
        for_each_neighbor(current, width, height, connectivity, |neighbor| {
            if distance[neighbor] > next_distance {
                distance[neighbor] = next_distance;
                queue.push_back(neighbor);
            }
        });
    }
    distance
        .into_iter()
        .map(|value| if value > amount { 255 } else { 0 })
        .collect()
}

/// Find opaque connected regions. Alpha values at or below `threshold` are background.
pub fn detect_components(
    alpha: &[u8],
    width: usize,
    height: usize,
    threshold: u8,
    connectivity: u8,
) -> Detection {
    let total = width * height;
    let mut labels = vec![0u32; total];
    let mut components: Vec<Component> = Vec::new();
    let mut stack: Vec<usize> = Vec::new();

    for start in 0..total {
        if alpha[start] <= threshold || labels[start] != 0 {
            continue;
        }
        let id = components.len() as u32 + 1;
        labels[start] = id;
        stack.push(start);
        let mut pixels = 0usize;
        let mut min_x = usize::MAX;
        let mut min_y = usize::MAX;
        let mut max_x = 0usize;
        let mut max_y = 0usize;
        while let Some(current) = stack.pop() {
            pixels += 1;
            let x = current % width;
            let y = current / width;
            min_x = min_x.min(x);
            max_x = max_x.max(x);
            min_y = min_y.min(y);
            max_y = max_y.max(y);
            for_each_neighbor(current, width, height, connectivity, |neighbor| {
                if labels[neighbor] == 0 && alpha[neighbor] > threshold {
                    labels[neighbor] = id;
                    stack.push(neighbor);
                }
            });
        }
        components.push(Component {
            id: components.len() + 1,
            x: min_x as u32,
            y: min_y as u32,
            width: (max_x - min_x + 1) as u32,
            height: (max_y - min_y + 1) as u32,
            pixels,
        });
    }

    Detection { components, labels }
}

/// Parse an RGB hex color (`#RRGGBB` or `RRGGBB`), returning `(r, g, b, 255)`.
pub fn parse_background(value: &str) -> Result<[u8; 4], String> {
    let text = value.strip_prefix('#').unwrap_or(value);
    if text.len() != 6 {
        return Err("Background must be a 6-digit RGB hex color (RRGGBB)".to_string());
    }
    if !text.bytes().all(|byte| byte.is_ascii_hexdigit()) {
        return Err("Background must contain only hexadecimal digits".to_string());
    }
    let channel = |range: std::ops::Range<usize>| {
        u8::from_str_radix(&text[range], 16).expect("validated hexadecimal digits parse")
    };
    Ok([channel(0..2), channel(2..4), channel(4..6), 255])
}

/// Python's `colorsys.hsv_to_rgb`, kept operation-for-operation for parity.
fn hsv_to_rgb(hue: f64, saturation: f64, value: f64) -> [f64; 3] {
    if saturation == 0.0 {
        return [value, value, value];
    }
    let index = (hue * 6.0) as i64;
    let fraction = hue * 6.0 - index as f64;
    let p = value * (1.0 - saturation);
    let q = value * (1.0 - saturation * fraction);
    let t = value * (1.0 - saturation * (1.0 - fraction));
    match index.rem_euclid(6) {
        0 => [value, t, p],
        1 => [q, value, p],
        2 => [p, value, t],
        3 => [p, q, value],
        4 => [t, p, value],
        _ => [value, p, q],
    }
}

fn to_channel(value: f64) -> u8 {
    // Python `round()` breaks ties to even, so `round_ties_even` is required for
    // identical identifiers. Plain multiplication (not `mul_add`) keeps the
    // intermediate rounding identical to Python's float arithmetic.
    (value * 255.0).round_ties_even().clamp(0.0, 255.0) as u8
}

/// Generate deterministic, visually separated RGB identifiers.
///
/// `reserved` (the background fill color) is never assigned to a component.
pub fn component_colors(components: &[Component], reserved: [u8; 3]) -> Vec<[u8; 3]> {
    let mut used: HashSet<[u8; 3]> = HashSet::new();
    used.insert(reserved);
    let mut colors = Vec::with_capacity(components.len());
    for component in components {
        let mut step: u64 = 0;
        loop {
            let hue = ((component.id as f64 + step as f64) * 0.618033988749895) % 1.0;
            let rgb = hsv_to_rgb(hue, 0.85, 0.95);
            let color = [to_channel(rgb[0]), to_channel(rgb[1]), to_channel(rgb[2])];
            if used.insert(color) {
                colors.push(color);
                break;
            }
            step += 1;
        }
    }
    colors
}

/// Format an RGB color as `#RRGGBB`.
pub fn hex_color(color: [u8; 3]) -> String {
    format!("#{:02X}{:02X}{:02X}", color[0], color[1], color[2])
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn detects_connected_regions_in_scan_order() {
        let width = 5;
        let height = 3;
        let mut alpha = vec![0u8; width * height];
        // Region A: (0,0)-(0,0); region B: (2,0)-(4,0).
        alpha[0] = 255;
        alpha[2..5].fill(255);
        let detection = detect_components(&alpha, width, height, 0, 8);
        assert_eq!(detection.components.len(), 2);
        assert_eq!(detection.components[0].pixels, 1);
        assert_eq!(detection.components[1].pixels, 3);
        assert_eq!(detection.components[1].x, 2);
        assert_eq!(detection.components[1].width, 3);
        assert_eq!(detection.labels[3], 2);
    }

    #[test]
    fn four_connectivity_splits_diagonals() {
        let width = 2;
        let mut alpha = vec![0u8; 4];
        alpha[0] = 255;
        alpha[3] = 255;
        assert_eq!(
            detect_components(&alpha, width, 2, 0, 8).components.len(),
            1
        );
        assert_eq!(
            detect_components(&alpha, width, 2, 0, 4).components.len(),
            2
        );
    }

    #[test]
    fn edge_trim_erodes_from_borders_and_background() {
        let width = 9;
        let mut alpha = vec![0u8; width * width];
        for y in 2..7 {
            for x in 2..7 {
                alpha[y * width + x] = 255;
            }
        }
        let trimmed = trim_edges(&alpha, width, width, 0, 8, 1);
        let detection = detect_components(&trimmed, width, width, 0, 8);
        assert_eq!(detection.components.len(), 1);
        assert_eq!(detection.components[0].x, 3);
        assert_eq!(detection.components[0].width, 3);
        assert_eq!(detection.components[0].pixels, 9);
    }

    #[test]
    fn colors_skip_the_reserved_background() {
        let components = vec![Component {
            id: 1,
            x: 0,
            y: 0,
            width: 1,
            height: 1,
            pixels: 1,
        }];
        let colors = component_colors(&components, [0, 0, 0]);
        assert_ne!(colors[0], [0, 0, 0]);
        // First identifier of the golden-ratio sequence, matching Python.
        assert_eq!(hex_color(colors[0]), "#2460F2");
    }

    #[test]
    fn parses_background_with_or_without_hash() {
        assert_eq!(parse_background("202020").unwrap(), [0x20, 0x20, 0x20, 255]);
        assert_eq!(
            parse_background("#AABBCC").unwrap(),
            [0xAA, 0xBB, 0xCC, 255]
        );
        assert!(parse_background("12345").is_err());
        assert!(parse_background("GGGGGG").is_err());
    }
}
