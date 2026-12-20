//! Read-only comparison and overview paths; neither materializes a full RGBA image.
use crate::color::{rgba, CLEAR};
use crate::surface::{Rect, Surface};
use rayon::prelude::*;
use std::sync::Arc;

pub type Comparison = (usize, usize, u8, Option<Rect>, Vec<Rect>);

#[derive(Default)]
struct Delta {
    count: usize,
    inside: usize,
    peak: u8,
    bounds: Option<Rect>,
}

fn union(a: Option<Rect>, b: Rect) -> Rect {
    match a {
        Some((x, y, u, v)) => (x.min(b.0), y.min(b.1), u.max(b.2), v.max(b.3)),
        None => b,
    }
}

impl Surface {
    /// Compare straight RGBA8, including near-transparent pixels. A shared tile
    /// is exactly equal. Distinct tiles may still encode to the same bytes.
    fn delta(&self, other: &Self, area: Rect, within: Rect, tolerance: u8) -> Delta {
        let mut delta = Delta::default();
        // Both tile sizes are powers of two. No sub-box straddles either grid.
        let step = self.side.min(other.side);
        for ty in area.1 / step..area.3.div_ceil(step) {
            let top = (ty * step).max(area.1);
            for tx in area.0 / step..area.2.div_ceil(step) {
                let left = (tx * step).max(area.0);
                let tile = |s: &Self| (top / s.side) * s.cols + left / s.side;
                let a = &self.tiles[tile(self)];
                let b = &other.tiles[tile(other)];
                match (a, b) {
                    (None, None) => continue,
                    (Some(p), Some(q)) if self.side == other.side && Arc::ptr_eq(p, q) => continue,
                    _ => (),
                }
                for y in top..((ty + 1) * step).min(area.3) {
                    let row_a = y % self.side * self.side;
                    let row_b = y % other.side * other.side;
                    for x in left..((tx + 1) * step).min(area.2) {
                        let p = a.as_ref().map_or(CLEAR, |t| t[row_a + x % self.side]);
                        let q = b.as_ref().map_or(CLEAR, |t| t[row_b + x % other.side]);
                        if p == q {
                            continue;
                        }
                        let [r, g, b, a] = rgba(p);
                        let [s, h, c, d] = rgba(q);
                        let peak = r
                            .abs_diff(s)
                            .max(g.abs_diff(h))
                            .max(b.abs_diff(c))
                            .max(a.abs_diff(d));
                        delta.peak = delta.peak.max(peak);
                        if peak <= tolerance {
                            continue;
                        }
                        delta.count += 1;
                        delta.inside += usize::from(
                            x >= within.0 && x < within.2 && y >= within.1 && y < within.3,
                        );
                        delta.bounds = Some(union(delta.bounds, (x, y, x + 1, y + 1)));
                    }
                }
            }
        }
        delta
    }

    pub fn compare(
        &self,
        other: &Self,
        area: Rect,
        within: Rect,
        tolerance: u8,
        details: bool,
        parallel: bool,
    ) -> Comparison {
        let (w, h) = (area.2 - area.0, area.3 - area.1);
        // At most 96 x 96 occupied cells cross the language boundary.
        let side = w
            .max(h)
            .div_ceil(96)
            .max(if details { 16 } else { 128 })
            .next_power_of_two();
        let cols = w.div_ceil(side);
        let cells = cols * h.div_ceil(side);
        let run = |i: usize| {
            let x = area.0 + (i % cols) * side;
            let y = area.1 + (i / cols) * side;
            let rect = (x, y, (x + side).min(area.2), (y + side).min(area.3));
            self.delta(other, rect, within, tolerance)
        };
        let parts: Vec<_> = if parallel && w * h >= 256 * 256 {
            (0..cells).into_par_iter().map(run).collect()
        } else {
            (0..cells).map(run).collect()
        };
        let mut total = Delta::default();
        let mut boxes = Vec::new();
        for part in parts {
            total.count += part.count;
            total.inside += part.inside;
            total.peak = total.peak.max(part.peak);
            if let Some(rect) = part.bounds {
                total.bounds = Some(union(total.bounds, rect));
                if details {
                    boxes.push(rect);
                }
            }
        }
        (total.count, total.inside, total.peak, total.bounds, boxes)
    }

    /// Average disjoint blocks of premultiplied, linear pixels for large overview
    /// panels. Accumulate in f64 so reducing an entire image to one pixel is stable.
    pub fn overview_into(&self, area: Rect, size: (usize, usize), parallel: bool, out: &mut [u8]) {
        self.overview_region(area, size, (0, 0, size.0, size.1), parallel, out);
    }

    /// Use the same source grid for a damaged subrectangle as for the entire
    /// overview. Re-scaling the changed area on its own would shift the edges.
    pub(crate) fn overview_region(
        &self,
        area: Rect,
        size: (usize, usize),
        region: Rect,
        parallel: bool,
        out: &mut [u8],
    ) {
        let (w, h) = size;
        let (left, top, right, bottom) = region;
        let stride = (right - left) * 4;
        debug_assert_eq!(out.len(), stride * (bottom - top));
        if (area.2 - area.0, area.3 - area.1) == size {
            self.pixels_into(
                (area.0 + left, area.1 + top, area.0 + right, area.1 + bottom),
                false,
                parallel,
                out,
            );
            return;
        }
        // All rows sample the same column boundaries. Compute each once,
        // even when a brush moves by a fraction of the viewport scale.
        let columns: Vec<_> = (left..=right)
            .map(|i| area.0 + (i * (area.2 - area.0) + w / 2) / w)
            .collect();
        let shift = self.side.trailing_zeros();
        let y_at = |j: usize| area.1 + (j * (area.3 - area.1) + h / 2) / h;
        let row = |(j, buffer): (usize, &mut [u8])| {
            let (y, b) = (y_at(j + top), y_at(j + top + 1));
            for (cell, pair) in buffer
                .as_chunks_mut::<4>()
                .0
                .iter_mut()
                .zip(columns.windows(2))
            {
                let (x, r) = (pair[0], pair[1]);
                let mut sum = [0_f64; 4];
                for ty in (y >> shift)..=((b - 1) >> shift) {
                    for tx in (x >> shift)..=((r - 1) >> shift) {
                        let Some(tile) = &self.tiles[ty * self.cols + tx] else {
                            continue;
                        };
                        let (ox, oy) = (tx * self.side, ty * self.side);
                        for v in y.max(oy)..b.min(oy + self.side) {
                            let start = (v - oy) * self.side;
                            let lo = x.max(ox) - ox;
                            let hi = r.min(ox + self.side) - ox;
                            for pixel in &tile[start + lo..start + hi] {
                                for k in 0..4 {
                                    sum[k] += f64::from(pixel[k]);
                                }
                            }
                        }
                    }
                }
                let n = ((r - x) * (b - y)) as f64;
                cell.copy_from_slice(&rgba(sum.map(|s| (s / n) as f32)));
            }
        };
        if parallel {
            out.par_chunks_exact_mut(stride).enumerate().for_each(row);
        } else {
            out.chunks_exact_mut(stride).enumerate().for_each(row);
        }
    }
}
