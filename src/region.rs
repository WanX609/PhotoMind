//! Region operations share the tiled, linear framebuffer with brush strokes.
use crate::color::{blend, lerp, rgba, scale, unpack_raster, Mode, Pixel, CLEAR};
use crate::surface::{Rect, Surface};

impl Surface {
    /// Four-connected scanline fill. Tolerance uses displayed RGBA, while an
    /// optional zero-valued selection boundary stops the region from leaking.
    pub fn connected(&self, seed: (usize, usize), tolerance: u8, limit: &[u8]) -> Vec<u8> {
        let mut result = vec![0; self.w * self.h];
        let start = self.pixel(seed.0, seed.1);
        let target = rgba(start);
        let matches = |x, y| {
            if !limit.is_empty() && limit[y * self.w + x] == 0 {
                return false;
            }
            let value = self.pixel(x, y);
            value == start
                || rgba(value)
                    .iter()
                    .zip(target)
                    .all(|(a, b)| a.abs_diff(b) <= tolerance)
        };
        let mut stack = vec![seed];
        while let Some((x, y)) = stack.pop() {
            let row = y * self.w;
            if result[row + x] != 0 || !matches(x, y) {
                continue;
            }
            let (mut left, mut right) = (x, x + 1);
            while left > 0 && result[row + left - 1] == 0 && matches(left - 1, y) {
                left -= 1;
            }
            while right < self.w && result[row + right] == 0 && matches(right, y) {
                right += 1;
            }
            result[row + left..row + right].fill(255);
            for line in [y.wrapping_sub(1), y + 1] {
                if line >= self.h {
                    continue;
                }
                let mut inside = false;
                for i in left..right {
                    let valid = result[line * self.w + i] == 0 && matches(i, line);
                    if !inside && valid {
                        stack.push((i, line));
                    }
                    inside = valid;
                }
            }
        }
        result
    }

    /// Sample the immutable source image directly, never an earlier rotated result.
    pub fn warp(
        &mut self,
        data: &[u8],
        size: (usize, usize),
        bounds: Rect,
        inverse: [f64; 6],
        replace: bool,
        lock: bool,
    ) {
        let (w, h) = size;
        let stride = if data.len() == 4 * w * h { 4 } else { 8 };
        let src = |x: usize, y: usize| unpack_raster(&data[stride * (y * w + x)..], stride);
        let sample = |u: f64, v: f64| -> Pixel {
            let x = (u - 0.5).clamp(0., (w - 1) as f64);
            let y = (v - 0.5).clamp(0., (h - 1) as f64);
            let (i, j) = (x as usize, y as usize);
            let (k, l) = ((i + 1).min(w - 1), (j + 1).min(h - 1));
            let (a, b) = (x.fract() as f32, y.fract() as f32);
            if a == 0. && b == 0. {
                return src(i, j);
            }
            lerp(
                lerp(src(i, j), src(k, j), a),
                lerp(src(i, l), src(k, l), a),
                b,
            )
        };
        let [a, b, c, d, e, f] = inverse;
        let du = 0.5 * (a.abs() + b.abs());
        let dv = 0.5 * (d.abs() + e.abs());
        let shrink = a.hypot(d) > 1.2 || b.hypot(e) > 1.2;
        self.visit(bounds, |x, y, row| {
            let py = y as f64 + 0.5;
            for (offset, p) in row.iter_mut().enumerate() {
                let px = (x + offset) as f64 + 0.5;
                let u = a * px + b * py + c;
                let v = d * px + e * py + f;
                if u + du <= 0. || v + dv <= 0. || u - du >= w as f64 || v - dv >= h as f64 {
                    continue;
                }
                let (q, coverage) =
                    if !shrink && u >= du && v >= dv && u + du <= w as f64 && v + dv <= h as f64 {
                        (sample(u, v), 1.)
                    } else {
                        // Integrate the transformed edge independently of the source alpha.
                        // In replace mode an empty source pixel clears only its own footprint.
                        let mut paint = CLEAR;
                        let mut count = 0;
                        for j in 0..4 {
                            let sy = (j as f64 - 1.5) * 0.25;
                            for i in 0..4 {
                                let sx = (i as f64 - 1.5) * 0.25;
                                let xx = u + a * sx + b * sy;
                                let yy = v + d * sx + e * sy;
                                if xx >= 0. && yy >= 0. && xx < w as f64 && yy < h as f64 {
                                    count += 1;
                                    let r = sample(xx, yy);
                                    for ch in 0..4 {
                                        paint[ch] += r[ch] * (1. / 16.);
                                    }
                                }
                            }
                        }
                        (paint, count as f32 / 16.)
                    };
                if replace && !lock {
                    let keep = scale(*p, 1. - coverage);
                    *p = std::array::from_fn(|i| keep[i] + q[i]);
                } else {
                    *p = blend(*p, q, Mode::Normal, lock);
                }
            }
        });
    }
}
