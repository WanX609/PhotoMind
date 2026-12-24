use crate::color::{
    blend, blend_srgb, is_clear, lerp, rgba, scale, unpack_raster, Mode, Pixel, CLEAR,
};
use crate::tile::Pixels;
use pyo3::prelude::*;
use rayon::prelude::*;
use std::sync::Arc;

pub type Rect = (usize, usize, usize, usize); // x0,y0,x1,y1; high ends exclusive
pub(crate) type Tile = Option<Arc<Pixels>>;

#[inline]
fn shares_tile(a: Option<&Arc<Pixels>>, b: Option<&Arc<Pixels>>) -> bool {
    match (a, b) {
        (None, None) => true,
        (Some(a), Some(b)) => Arc::ptr_eq(a, b),
        _ => false,
    }
}

#[inline]
fn writable(tile: &mut Tile, side: usize) -> &mut Pixels {
    Arc::make_mut(tile.get_or_insert_with(|| Arc::new(Pixels::filled(side * side, CLEAR))))
}

// Monotone cubic interpolation. Zero endpoint slopes join a constant outside color
// without a visible rim. A turn or flat channel at an interior knot stays flat there.
fn shade_slopes(stops: &[(f32, Pixel)]) -> Vec<Pixel> {
    let mut slopes = vec![CLEAR; stops.len()];
    for (i, tri) in stops.windows(3).enumerate() {
        slopes[i + 1] = std::array::from_fn(|k| {
            let slope = |a: usize, b: usize| {
                (tri[b].1[k] as f64 - tri[a].1[k] as f64) / (tri[b].0 as f64 - tri[a].0 as f64)
            };
            let (l, r) = (slope(0, 1), slope(1, 2));
            if l * r <= 0. {
                0.
            } else {
                // Only the narrowest subnormal intervals can exceed the f32 range.
                (2. * l * r / (l + r)).clamp(-(f32::MAX as f64), f32::MAX as f64) as f32
            }
        });
    }
    slopes
}

#[pyclass(module = "impasto._native")]
#[derive(Clone)]
pub struct Surface {
    pub w: usize,
    pub h: usize,
    pub side: usize,
    pub cols: usize,
    pub(crate) tiles: Vec<Tile>,
    pub clip: Rect,
    // Temporary work mask for a wet crop only. Never part of a cached tile.
    pub(crate) pickups: Option<Arc<[u64]>>,
}

impl Surface {
    pub fn empty(w: usize, h: usize, side: usize) -> Self {
        let cols = w.div_ceil(side);
        Self {
            w,
            h,
            side,
            cols,
            tiles: vec![None; cols * h.div_ceil(side)],
            clip: (0, 0, w, h),
            pickups: None,
        }
    }
    pub fn can_split_rows(&self) -> bool {
        // Each worker needs a sparse index, never a copy of the pixel buffers.
        self.pickups.is_none()
            && self.clip.1 / self.side < (self.clip.3 - 1) / self.side
            && self.tiles.len() <= 65536
            && rayon::current_num_threads() > 1
    }

    /// Give each worker exclusive tile rows in canvas coordinates. The caller
    /// guarantees that no output depends on a pixel from a different band.
    pub fn parallel_rows(
        &mut self,
        top: usize,
        bottom: usize,
        jobs: usize,
        paint: impl Fn(&mut Self) -> usize + Send + Sync,
    ) -> usize {
        let (w, h, side, cols, clip) = (self.w, self.h, self.side, self.cols, self.clip);
        let first = top / side;
        let end = bottom.div_ceil(side);
        let rows = (end - first).div_ceil(jobs);
        self.tiles[first * cols..end * cols]
            .par_chunks_mut(cols * rows)
            .enumerate()
            .map(|(i, tiles)| {
                let row = first + i * rows;
                let top = (row * side).max(clip.1);
                let bottom = ((row + rows).min(end) * side).min(clip.3);
                let mut band = Self::empty(w, h, side);
                band.clip = (clip.0, top, clip.2, bottom);
                let start = row * cols;
                let range = start..start + tiles.len();
                band.tiles[range.clone()].swap_with_slice(tiles);
                let count = paint(&mut band);
                band.tiles[range].swap_with_slice(tiles);
                count
            })
            .sum()
    }

    #[inline]
    pub fn pixel(&self, x: usize, y: usize) -> Pixel {
        let t = self.side;
        // Tiles and the one-pixel sampler both use power-of-two strides.
        let shift = t.trailing_zeros();
        let tile = &self.tiles[(y >> shift) * self.cols + (x >> shift)];
        tile.as_ref()
            .map_or(CLEAR, |p| p[(y & (t - 1)) * t + (x & (t - 1))])
    }
    pub fn allocated(&self) -> usize {
        self.tiles.iter().filter(|x| x.is_some()).count()
    }
    #[inline]
    pub fn bounds(&self, rect: Rect) -> Rect {
        (
            rect.0.max(self.clip.0),
            rect.1.max(self.clip.1),
            rect.2.min(self.clip.2),
            rect.3.min(self.clip.3),
        )
    }
    pub(crate) fn same_grid(&self, src: &Self) -> bool {
        (self.w, self.h, self.side) == (src.w, src.h, src.side)
    }

    /// Copy or clear the exact damage on a matching tile grid. Interior tiles
    /// can be shared. Only a partially covered edge may need a writable copy.
    pub(crate) fn replace_clip(&mut self, source: Option<&Self>) {
        let (l, t, r, b) = self.clip;
        let side = self.side;
        for ty in t / side..b.div_ceil(side) {
            let y0 = t.saturating_sub(ty * side);
            let y1 = (b - ty * side).min(side);
            for tx in l / side..r.div_ceil(side) {
                let index = ty * self.cols + tx;
                let cell = &mut self.tiles[index];
                let src = source.and_then(|s| s.tiles[index].as_ref());
                if shares_tile(cell.as_ref(), src) {
                    continue;
                }
                let x0 = l.saturating_sub(tx * side);
                let x1 = (r - tx * side).min(side);
                if x0 == 0 && y0 == 0 && x1 == side && y1 == side {
                    // A raster import can allocate even wholly transparent tiles.
                    *cell = src.filter(|data| !data.iter().all(is_clear)).cloned();
                    continue;
                }
                let pixels = writable(cell, side);
                for y in y0..y1 {
                    let span = y * side + x0..y * side + x1;
                    if let Some(data) = src {
                        pixels[span.clone()].copy_from_slice(&data[span]);
                    } else {
                        pixels[span].fill(CLEAR);
                    }
                }
                // A removed mark may have been the last nonempty pixel.
                if pixels.iter().all(is_clear) {
                    *cell = None;
                }
            }
        }
    }

    /// Replace only the overlapping area, respecting the destination damage clip.
    /// Walk the two tile grids together so untouched transparent tiles stay sparse.
    pub fn translated_copy(&mut self, src: &Self, dx: i64, dy: i64) {
        if dx == 0 && dy == 0 && self.same_grid(src) {
            return self.replace_clip(Some(src));
        }
        let (left, top, right, bottom) = self.bounds((
            dx.max(0) as usize,
            dy.max(0) as usize,
            (dx + src.w as i64).max(0) as usize,
            (dy + src.h as i64).max(0) as usize,
        ));
        if right <= left || bottom <= top {
            return;
        }
        let (t, u) = (self.side, src.side);
        for y in top..bottom {
            let sy = (y as i64 - dy) as usize;
            let mut x = left;
            while x < right {
                let sx = (x as i64 - dx) as usize;
                let len = (right - x).min(t - x % t).min(u - sx % u);
                let from = &src.tiles[(sy / u) * src.cols + sx / u];
                let to = &mut self.tiles[(y / t) * self.cols + x / t];
                if from.is_some() || to.is_some() {
                    let dst = writable(to, t);
                    let start = (y % t) * t + x % t;
                    let out = &mut dst[start..start + len];
                    if let Some(tile) = from {
                        let k = (sy % u) * u + sx % u;
                        out.copy_from_slice(&tile[k..k + len]);
                    } else {
                        out.fill(CLEAR);
                    }
                }
                x += len;
            }
        }
    }

    /// Copy a clipped stroke patch without allocating or detaching canvas tiles.
    pub fn capture(&self, (x0, y0, x1, y1): Rect, scratch: &mut Vec<Pixel>) {
        let t = self.side;
        scratch.clear();
        for y in y0..y1 {
            for tx in x0 / t..x1.div_ceil(t) {
                let x = x0.max(tx * t);
                let n = x1.min((tx + 1) * t) - x;
                if let Some(tile) = &self.tiles[(y / t) * self.cols + tx] {
                    let start = (y % t) * t + x % t;
                    scratch.extend_from_slice(&tile[start..start + n]);
                } else {
                    scratch.resize(scratch.len() + n, CLEAR);
                }
            }
        }
    }

    /// Yield a bounded set of rows inside a sparse tile. Used by brush dabs.
    pub fn visit(&mut self, rect: Rect, f: impl FnMut(usize, usize, &mut [Pixel])) {
        self.rows::<true>(rect, f);
    }
    /// Evaluate brush fibres only in requested pixels and in the sparse
    /// footprint needed for subsequent pickups. Keep original coordinates.
    pub(crate) fn imprint(
        &mut self,
        rect: Rect,
        mut paint: impl FnMut(usize, usize, &mut [Pixel]),
    ) {
        let Some(bits) = self.pickups.take() else {
            return self.visit(rect, paint);
        };
        let stride = self.w.div_ceil(64);
        self.visit(rect, |left, y, row| {
            let right = left + row.len();
            for i in left / 64..right.div_ceil(64) {
                let mut word = bits[y * stride + i] & crate::brush::demand::mask(i, left, right);
                while word != 0 {
                    let start = word.trailing_zeros();
                    let length = (word >> start).trailing_ones();
                    let x = i * 64 + start as usize;
                    paint(x, y, &mut row[x - left..x - left + length as usize]);
                    if start + length == 64 {
                        break;
                    }
                    word &= u64::MAX << (start + length);
                }
            }
        });
        self.pickups = Some(bits);
    }
    // During a stroke every painted tile has become unique. Finishing passes
    // can skip absent or still shared tiles even inside the stroke's bounds.
    pub fn finish_rows(&mut self, rect: Rect, f: impl FnMut(usize, usize, &mut [Pixel])) {
        self.rows::<false>(rect, f);
    }

    fn rows<const ALLOCATE: bool>(
        &mut self,
        rect: Rect,
        mut f: impl FnMut(usize, usize, &mut [Pixel]),
    ) {
        let (x0, y0, x1, y1) = self.bounds(rect);
        if x0 >= x1 || y0 >= y1 {
            return;
        }
        let t = self.side;
        for ty in y0 / t..y1.div_ceil(t) {
            for tx in x0 / t..x1.div_ceil(t) {
                let cell = &mut self.tiles[ty * self.cols + tx];
                let buf = if ALLOCATE {
                    writable(cell, t)
                } else if let Some(buf) = cell.as_mut().and_then(Arc::get_mut) {
                    buf
                } else {
                    continue;
                };
                let left = x0.max(tx * t);
                let right = x1.min((tx + 1) * t);
                for y in y0.max(ty * t)..y1.min((ty + 1) * t) {
                    let start = (y % t) * t + left % t;
                    f(left, y, &mut buf[start..start + right - left]);
                }
            }
        }
    }
    pub fn mix_selection(
        &mut self,
        before: &Self,
        mask: &[u8],
        parallel: bool,
        srgb: bool,
        amount: f32,
    ) {
        let (t, w, h, cols) = (self.side, self.w, self.h, self.cols);
        let restrict_tile = |(i, tile): (usize, &mut Tile)| {
            let old = &before.tiles[i];
            if shares_tile(tile.as_ref(), old.as_ref()) {
                return;
            }
            let x0 = (i % cols) * t;
            let y0 = (i / cols) * t;
            let dst = writable(tile, t);
            for y in 0..t.min(h - y0) {
                for x in 0..t.min(w - x0) {
                    let j = y * t + x;
                    let alpha = if mask.is_empty() {
                        amount
                    } else {
                        (mask[(y0 + y) * w + x0 + x] as f32 / 255.) * amount
                    };
                    if alpha != 1. {
                        let base = old.as_ref().map_or(CLEAR, |a| a[j]);
                        dst[j] = if srgb {
                            crate::color::lerp_srgb(base, dst[j], alpha)
                        } else {
                            lerp(base, dst[j], alpha)
                        };
                    }
                }
            }
        };
        if parallel && self.tiles.len() > 8 {
            self.tiles
                .par_iter_mut()
                .enumerate()
                .for_each(restrict_tile);
        } else {
            self.tiles.iter_mut().enumerate().for_each(restrict_tile);
        }
    }

    pub fn pixels_into(&self, rect: Rect, linear: bool, parallel: bool, out: &mut [u8]) {
        let (x0, y0, x1, y1) = rect;
        let stride = if linear { 16 } else { 4 };
        let row = (x1 - x0) * stride;
        debug_assert_eq!(out.len(), (y1 - y0) * row);
        let write = |(dy, buf): (usize, &mut [u8])| {
            let y = y0 + dy;
            let t = self.side;
            let tile_row = (y / t) * self.cols;
            let tile_y = (y % t) * t;
            // Read contiguous spans. Empty tiles require no gamma or division work.
            for tx in x0 / t..x1.div_ceil(t) {
                let left = x0.max(tx * t);
                let right = x1.min((tx + 1) * t);
                let bytes = &mut buf[(left - x0) * stride..(right - x0) * stride];
                let Some(tile) = &self.tiles[tile_row + tx] else {
                    bytes.fill(0);
                    continue;
                };
                let start = tile_y + left % t;
                let values = &tile[start..start + right - left];
                if linear {
                    for (p, dst) in values.iter().zip(bytes.as_chunks_mut::<16>().0) {
                        for c in 0..4 {
                            let v = if c == 3 || p[3] == 0. {
                                p[c]
                            } else {
                                p[c] / p[3]
                            };
                            dst[c * 4..c * 4 + 4].copy_from_slice(&v.to_le_bytes());
                        }
                    }
                } else {
                    for (&p, dst) in values.iter().zip(bytes.as_chunks_mut::<4>().0) {
                        *dst = rgba(p);
                    }
                }
            }
        };
        if parallel && out.len() >= 262144 {
            out.par_chunks_mut(row).enumerate().for_each(write);
        } else {
            out.chunks_mut(row).enumerate().for_each(write);
        }
    }
    /// Composite an isolated layer, using the base sibling as the clipping destination.
    pub fn over(
        &mut self,
        source: &Self,
        opacity: f32,
        mode: Mode,
        clip: bool,
        parallel: bool,
        srgb: bool,
    ) {
        let t = self.side;
        let merge = |(i, target): (usize, &mut Tile)| {
            let Some(src) = &source.tiles[i] else { return };
            if target.is_none() && (clip || mode == Mode::Erase) {
                return;
            }
            if target.is_none() && opacity == 1. && mode == Mode::Normal {
                *target = Some(Arc::clone(src));
                return;
            }
            let dst = writable(target, t);
            let src = &src[..];
            for (j, p) in dst.iter_mut().enumerate() {
                // A clipped stack is isolated. Source-atop retains the base's fractional
                // edge coverage. Erasing can only cut into this group, never the backdrop.
                let lock = clip && mode != Mode::Erase;
                let source = scale(src[j], opacity);
                *p = if srgb {
                    blend_srgb(*p, source, mode, lock)
                } else {
                    blend(*p, source, mode, lock)
                };
            }
        };
        if parallel && self.tiles.len() > 8 {
            self.tiles.par_iter_mut().enumerate().for_each(merge);
        } else {
            self.tiles.iter_mut().enumerate().for_each(merge);
        }
    }

    pub fn apply_alpha(&mut self, mask: &[u8], opacity: f32) {
        let w = self.w;
        let t = self.side;
        let cols = self.cols;
        let h = self.h;
        for (i, tile) in self.tiles.iter_mut().enumerate() {
            let Some(tile) = tile else { continue };
            let x0 = (i % cols) * t;
            let y0 = (i / cols) * t;
            let pixels = Arc::make_mut(tile);
            for y in 0..t.min(h - y0) {
                for x in 0..t.min(w - x0) {
                    let a = if mask.is_empty() {
                        1.
                    } else {
                        mask[(y0 + y) * w + x0 + x] as f32 / 255.
                    };
                    let p = &mut pixels[y * t + x];
                    *p = scale(*p, a * opacity);
                }
            }
        }
    }

    /// The straight RGBA8 or linear RGBA16 buffer is never retained by a snapshot.
    pub fn paste(
        &mut self,
        pos: (i32, i32),
        w: usize,
        h: usize,
        data: &[u8],
        replace: bool,
        lock: bool,
    ) {
        let (ox, oy) = pos;
        let stride = if data.len() == w * h * 4 { 4 } else { 8 };
        let x1 = (ox as i64 + w as i64).max(0) as usize;
        let y1 = (oy as i64 + h as i64).max(0) as usize;
        self.visit(
            (ox.max(0) as usize, oy.max(0) as usize, x1, y1),
            |x, y, row| {
                let offset = ((y as i64 - oy as i64) as usize * w
                    + (x as i64 - ox as i64) as usize)
                    * stride;
                for (i, p) in row.iter_mut().enumerate() {
                    let q = unpack_raster(&data[offset + stride * i..], stride);
                    *p = if replace && !lock {
                        q
                    } else {
                        blend(*p, q, Mode::Normal, lock)
                    };
                }
            },
        );
    }

    pub fn gradient(
        &mut self,
        a: (f32, f32),
        b: (f32, f32),
        start: Pixel,
        end: Pixel,
        radial: bool,
        lock: bool,
    ) {
        let dx = b.0 - a.0;
        let dy = b.1 - a.1;
        let d2 = (dx * dx + dy * dy).max(1e-10);
        self.visit(self.clip, |x, y, row| {
            let v = y as f32 + 0.5 - a.1;
            for (i, p) in row.iter_mut().enumerate() {
                let u = (i + x) as f32 + 0.5 - a.0;
                let t = if radial {
                    ((u * u + v * v) / d2).sqrt()
                } else {
                    (dx * u + dy * v) / d2
                };
                *p = blend(*p, lerp(start, end, t.clamp(0., 1.)), Mode::Normal, lock);
            }
        });
    }

    /// Project onto an oriented axis, preserving premultiplied alpha across transparent stops.
    #[allow(clippy::too_many_arguments)]
    pub fn shade_pixels(
        &mut self,
        a: (f32, f32),
        b: (f32, f32),
        stops: &[(f32, Pixel)],
        radial: bool,
        aspect: f32,
        grain: f32,
        seed: u32,
        smooth: bool,
        lock: bool,
        mask: &[u8],
    ) {
        let slopes = smooth.then(|| shade_slopes(stops));
        let (dx, dy) = (b.0 - a.0, b.1 - a.1);
        let norm = 1.0 / (dx * dx + dy * dy).max(1e-10);
        let w = self.w;
        let mut bounds = self.clip;
        if !mask.is_empty() {
            let (left, top, right, bottom) = self.clip;
            bounds = (right, bottom, left, top);
            for y in top..bottom {
                let row = &mask[y * w + left..y * w + right];
                if let Some(first) = row.iter().position(|&v| v != 0) {
                    bounds.0 = bounds.0.min(left + first);
                    bounds.1 = bounds.1.min(y);
                    bounds.2 = bounds
                        .2
                        .max(left + row.iter().rposition(|&v| v != 0).unwrap() + 1);
                    bounds.3 = y + 1;
                }
            }
        }
        self.visit(bounds, |x, y, row| {
            let v = y as f32 + 0.5 - a.1;
            for (i, p) in row.iter_mut().enumerate() {
                let coverage = if mask.is_empty() {
                    255
                } else {
                    mask[y * w + x + i]
                };
                if coverage == 0 {
                    continue;
                }
                let u = (x + i) as f32 + 0.5 - a.0;
                let along = (u * dx + v * dy) * norm;
                let t = if radial {
                    let across = (v * dx - u * dy) * norm / aspect;
                    (along * along + across * across).sqrt()
                } else {
                    along
                }
                .clamp(0., 1.);
                let hi = stops.partition_point(|s| s.0 < t).max(1);
                let (lo, c0) = stops[hi - 1];
                let (end, c1) = stops[hi];
                let width = end - lo;
                let s = (t - lo) / width;
                let mut color = if let Some(m) = &slopes {
                    let mut c = lerp(c0, c1, s * s * (3. - 2. * s));
                    for (k, ch) in c.iter_mut().enumerate() {
                        *ch += s * (1. - s) * width * ((1. - s) * m[hi - 1][k] - s * m[hi][k]);
                    }
                    let alpha = c[3].clamp(0., 1.);
                    c[3] = alpha;
                    for ch in &mut c[..3] {
                        *ch = ch.clamp(0., alpha);
                    }
                    c
                } else {
                    lerp(c0, c1, s)
                };
                if grain > 0. {
                    // Canvas coordinates keep noise identical across tiles and partial redraws.
                    let mut h = seed ^ (y as u32).wrapping_mul(0x9e3779b9) ^ (x + i) as u32;
                    h = (h ^ (h >> 16)).wrapping_mul(0x7feb352d);
                    h = (h ^ (h >> 15)).wrapping_mul(0x846ca68b);
                    let gain = 1. + grain * (h as f32 / u32::MAX as f32 - 0.5);
                    let alpha = color[3];
                    for c in &mut color[..3] {
                        *c = (*c * gain).min(alpha);
                    }
                }
                let painted = blend(*p, color, Mode::Normal, lock);
                *p = if coverage == 255 {
                    painted
                } else {
                    lerp(*p, painted, coverage as f32 / 255.)
                };
            }
        });
    }

    /// Even-odd polygon scan conversion with four subrows and fractional horizontal coverage.
    pub fn polygon(&mut self, points: &[(f32, f32)], color: Pixel, lock: bool) {
        let top = points
            .iter()
            .map(|p| p.1 as usize)
            .min()
            .unwrap()
            .max(self.clip.1);
        let bottom = points
            .iter()
            .map(|p| p.1.ceil() as usize)
            .max()
            .unwrap()
            .min(self.clip.3);
        let mut coverage = vec![0.; self.w];
        let mut xs = Vec::new();
        for y in top..bottom {
            let mut left = self.w;
            let mut right = 0;
            for sub in 0..4 {
                let sy = y as f32 + (sub as f32 + 0.5) / 4.;
                xs.clear();
                let mut a = points[points.len() - 1];
                for &b in points {
                    if (a.1 > sy) != (b.1 > sy) {
                        xs.push(a.0 + (sy - a.1) / (b.1 - a.1) * (b.0 - a.0));
                    }
                    a = b;
                }
                xs.sort_unstable_by(f32::total_cmp);
                for span in xs.as_chunks::<2>().0 {
                    let x0 = (span[0] as usize).max(self.clip.0);
                    let x1 = (span[1].ceil() as usize).min(self.clip.2);
                    if x1 <= x0 {
                        continue;
                    }
                    left = left.min(x0);
                    right = right.max(x1);
                    for (j, c) in coverage[x0..x1].iter_mut().enumerate() {
                        let x = (x0 + j) as f32;
                        *c += 0.25 * ((x + 1.).min(span[1]) - x.max(span[0]));
                    }
                }
            }
            if left < right {
                self.visit((left, y, right, y + 1), |x, _, row| {
                    for (i, p) in row.iter_mut().enumerate() {
                        *p = blend(
                            *p,
                            scale(color, coverage[x + i].clamp(0., 1.)),
                            Mode::Normal,
                            lock,
                        );
                    }
                });
                coverage[left..right].fill(0.);
            }
        }
    }
}
