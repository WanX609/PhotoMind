//! Still previews use the same display-referred, alpha-weighted Lanczos
//! filter as a resized PNG. Keep one source row per worker, including on
//! very large canvases. Linear-light brush math and live damage grids stay
//! independent of the filter used for inspecting finished paint.

use crate::surface::{Rect, Surface};
use rayon::prelude::*;
use std::f64::consts::PI;
use std::sync::Arc;

// Leave headroom for negative lobes and round once per axis, like an
// eight-bit image resize. The largest supported input axis is 32768.
const ONE: i32 = 1 << 22;
const BIAS: [i32; 4] = [ONE / 2; 4];

struct Tap {
    first: usize,
    weights: Arc<[i32]>,
}

impl Tap {
    fn end(&self) -> usize {
        self.first + self.weights.len()
    }
}

fn axis(src: usize, dst: usize) -> Vec<Tap> {
    if src == dst {
        let unit: Arc<[i32]> = Arc::new([ONE]);
        return (0..dst)
            .map(|first| Tap {
                first,
                weights: unit.clone(),
            })
            .collect();
    }
    // A rational reduction repeats its coefficients, except at clipped edges.
    let (mut a, mut b) = (src, dst);
    while b != 0 {
        (a, b) = (b, a % b);
    }
    let period = dst / a;
    let scale = src as f64 / dst as f64;
    let boundary = |v: f64| ((v + 0.5) as usize).min(src);
    let mut taps: Vec<Tap> = Vec::with_capacity(dst);
    let mut values = Vec::new();
    for j in 0..dst {
        let center = scale * (j as f64 + 0.5);
        let first = boundary(center - 3. * scale);
        let last = boundary(center + 3. * scale);
        if j >= period {
            let old = &taps[j - period];
            if old.first + src / a == first && old.end() + src / a == last {
                taps.push(Tap {
                    first,
                    weights: old.weights.clone(),
                });
                continue;
            }
        }
        values.clear();
        for i in first..last {
            let x = (i as f64 + 0.5 - center) * PI / scale;
            values.push(if x == 0. {
                1.
            } else {
                x.sin() * (x / 3.).sin() * 3. / (x * x)
            });
        }
        let factor = ONE as f64 / values.iter().sum::<f64>();
        let weights = values.iter().map(|w| (w * factor).round() as i32).collect();
        taps.push(Tap { first, weights });
    }
    taps
}

#[inline]
fn add(sum: &mut [i32; 4], p: [u8; 4], weight: i32) {
    for k in 0..4 {
        sum[k] += i32::from(p[k]) * weight;
    }
}

#[inline]
fn bytes(sum: [i32; 4]) -> [u8; 4] {
    sum.map(|v| (v / ONE).clamp(0, 255) as u8)
}

fn horizontal(columns: &[Tap], origin: usize, pixels: &[[u8; 4]], dst: &mut [[u8; 4]]) {
    for (p, t) in dst.iter_mut().zip(columns) {
        let mut sum = BIAS;
        let span = &pixels[t.first - origin..t.end() - origin];
        for (&v, &weight) in span.iter().zip(t.weights.iter()) {
            add(&mut sum, v, weight);
        }
        *p = bytes(sum);
    }
}

impl Surface {
    pub(crate) fn display_into(
        &self,
        (x, y, r, b): Rect,
        (w, h): (usize, usize),
        parallel: bool,
        vertical_first: bool,
        out: &mut [u8],
    ) {
        if (r - x, b - y) == (w, h) {
            self.pixels_into((x, y, r, b), false, parallel, out);
            return;
        }
        let columns = axis(r - x, w);
        let rows = axis(b - y, h);
        let stride = if vertical_first { r - x } else { w };
        let mut height = (65536 / stride).clamp(8, 128);
        if parallel {
            height = height.min(h.div_ceil(rayon::current_num_threads()).max(8));
        }
        let band = |(i, data): (usize, &mut [u8])| {
            let start = i * height;
            let taps = &rows[start..start + data.len() / (4 * w)];
            let inputs = (y + taps[0].first)..(y + taps.last().unwrap().end());
            let tiles = |ty: usize| {
                let base = ty * self.cols;
                &self.tiles[base + x / self.side..base + r.div_ceil(self.side)]
            };
            // Bound this band by occupied tiles, but keep all filter lobes
            // touching the boundary. The sampling grid never changes.
            let mut left = r;
            let mut right = x;
            for ty in inputs.start / self.side..inputs.end.div_ceil(self.side) {
                let row = tiles(ty);
                if let Some(lo) = row.iter().position(Option::is_some) {
                    let hi = row.iter().rposition(Option::is_some).unwrap() + 1;
                    left = left.min((x / self.side + lo) * self.side);
                    right = right.max((x / self.side + hi) * self.side);
                }
            }
            if left >= right {
                data.fill(0);
                return;
            }
            let lo = columns.partition_point(|t| x + t.end() <= left);
            let hi = columns.partition_point(|t| x + t.first < right);
            let cols = &columns[lo..hi];
            let from = cols[0].first;
            let to = cols.last().unwrap().end();
            let stride = if vertical_first {
                to - from
            } else {
                cols.len()
            };
            let mut sums = vec![BIAS; taps.len() * stride];
            let mut source = vec![0; (to - from) * 4];
            let mut reduced = vec![[0; 4]; cols.len()];
            let mut first = 0;
            for row in inputs {
                if tiles(row / self.side).iter().all(Option::is_none) {
                    continue;
                }
                self.pixels_into((x + from, row, x + to, row + 1), false, false, &mut source);
                let pixels = source.as_chunks_mut::<4>().0;
                for pixel in &mut *pixels {
                    let a = u16::from(pixel[3]);
                    if a != 255 {
                        for v in &mut pixel[..3] {
                            *v = ((u16::from(*v) * a + 127) / 255) as u8;
                        }
                    }
                }
                let input = if vertical_first {
                    &*pixels
                } else {
                    horizontal(cols, from, pixels, &mut reduced);
                    &reduced[..]
                };
                // One input row contributes to at most six output rows.
                let j = row - y;
                while taps[first].end() <= j {
                    first += 1;
                }
                for (t, line) in taps[first..]
                    .iter()
                    .zip(sums[first * stride..].chunks_exact_mut(stride))
                {
                    if t.first > j {
                        break;
                    }
                    let weight = t.weights[j - t.first];
                    for (sum, &p) in line.iter_mut().zip(input) {
                        add(sum, p, weight);
                    }
                }
            }
            if cols.len() < w {
                data.fill(0);
            }
            for (row, sums) in data.chunks_exact_mut(w * 4).zip(sums.chunks_exact(stride)) {
                let dst = &mut row.as_chunks_mut::<4>().0[lo..hi];
                let line = if vertical_first {
                    source.as_chunks_mut::<4>().0
                } else {
                    &mut *dst
                };
                for (p, &sum) in line.iter_mut().zip(sums) {
                    *p = bytes(sum);
                }
                if vertical_first {
                    horizontal(cols, from, source.as_chunks::<4>().0, dst);
                }
                for pixel in dst {
                    let a = u16::from(pixel[3]);
                    if a != 0 && a != 255 {
                        for v in &mut pixel[..3] {
                            *v = ((u16::from(*v) * 255 / a).min(255)) as u8;
                        }
                    }
                }
            }
        };
        if parallel {
            out.par_chunks_mut(height * w * 4)
                .enumerate()
                .for_each(band);
        } else {
            out.chunks_mut(height * w * 4).enumerate().for_each(band);
        }
    }
}
