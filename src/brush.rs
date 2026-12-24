//! A continuous path produces a single stream of imprints, independent of tile boundaries.
use crate::color::{blend, decode, lerp, scale, Mode, Pixel, CLEAR};
use crate::surface::{Rect, Surface};
use serde::Deserialize;

pub(crate) mod demand;

#[derive(Clone, Deserialize, PartialEq)]
#[serde(rename_all = "snake_case")]
pub enum Shape {
    Round,
    Flat,
    Bristle,
    Fiber,
    Tip,
}

#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Brush {
    pub shape: Shape,
    pub mode: Mode,
    pub opacity: f32,
    pub flow: f32,
    pub hardness: f32,
    pub spacing: f32,
    pub aspect: f32,
    pub angle: f32,
    pub follow: bool,
    pub pressure_size: f32,
    pub pressure_flow: f32,
    pub pressure_gamma: f32,
    pub velocity: f32,
    pub tilt: f32,
    pub taper: f32,
    pub scatter: f32,
    pub jitter: f32,
    pub grain: f32,
    pub bristles: u32,
    pub tips: u32,
    pub wet: f32,
    #[serde(default)]
    pub pigment: f32,
    #[serde(default)]
    pub pooling: f32,
    #[serde(default)]
    pub relief: f32,
    #[serde(default)]
    pub wicking: f32,
    pub pickup: f32,
    pub depletion: f32,
    pub variation: f32,
    pub secondary: Option<[u8; 3]>,
    pub tip_width: usize,
    pub tip_height: usize,
    #[serde(default)]
    pub texture_width: usize,
    #[serde(default)]
    pub texture_height: usize,
}
impl Brush {
    // Include scatter, an arbitrarily rotated tip and the filter footprint.
    fn padding(&self, size: f32) -> f32 {
        (1. + self.scatter) * size + 4.
    }

    pub fn validate(&self, tip: &[u8], texture: &[u8]) -> Result<(), String> {
        let unit = [
            self.opacity,
            self.flow,
            self.hardness,
            self.pressure_size,
            self.pressure_flow,
            self.velocity,
            self.tilt,
            self.jitter,
            self.grain,
            self.wet,
            self.pigment,
            self.pooling,
            self.relief,
            self.wicking,
            self.pickup,
            self.depletion,
            self.variation,
        ];
        if unit.iter().any(|v| !(0.0..=1.0).contains(v))
            || (self.relief > 0. && self.shape != Shape::Fiber)
            || (self.wicking > 0. && self.shape != Shape::Round)
            || !(0.01..=8.).contains(&self.spacing)
            || !(0.02..=1.).contains(&self.aspect)
            || !(0.05..=8.).contains(&self.pressure_gamma)
            || !(0.0..=0.5).contains(&self.taper)
            || !(0.0..=6.).contains(&self.scatter)
            || !(1..=512).contains(&self.bristles)
            || !(1..=16).contains(&self.tips)
            || self.angle.abs() > 36000.
        {
            return Err("invalid brush parameters".into());
        }
        if self.tip_width > 4096
            || self.tip_height > 4096
            || self.tip_width * self.tip_height != tip.len()
            || (self.shape == Shape::Tip) == tip.is_empty()
        {
            return Err("invalid brush tip dimensions".into());
        }
        if self.texture_width > 4096
            || self.texture_height > 4096
            || self.texture_width * self.texture_height != texture.len()
        {
            return Err("invalid texture dimensions".into());
        }
        Ok(())
    }
}

// x, y, pressure, seconds, tilt x, tilt y, rotation in degrees
type Point = [f32; 7];
const POINT_BYTES: usize = 7 * 4;
const MIN_STEP: f32 = 0.35;
const REPEAT_POINTS: usize = 1024;
fn point(data: &[u8]) -> Point {
    std::array::from_fn(|i| f32::from_le_bytes(data[4 * i..4 * i + 4].try_into().unwrap()))
}
fn hash(mut x: u32) -> u32 {
    x ^= x >> 16;
    x = x.wrapping_mul(0x7feb352d);
    x ^= x >> 15;
    x = x.wrapping_mul(0x846ca68b);
    x ^ (x >> 16)
}
fn random(v: u32) -> f32 {
    (hash(v) >> 8) as f32 * (1. / 16777216.)
}

#[inline]
fn paper_noise(x: usize, y: usize) -> f32 {
    random((x as u32).wrapping_mul(2654435761) ^ (y as u32).wrapping_mul(668265263))
}

// Continuous paper absorption in canvas space. Consecutive imprints along a
// wash share the same edge pattern, even at tile and selection boundaries.
fn paper_field(x: usize, y: usize, pitch: usize) -> f32 {
    let curve = |v: usize| {
        let t = (v % pitch) as f32 / pitch as f32;
        t * t * (3. - 2. * t)
    };
    let (i, j) = (x / pitch, y / pitch);
    let tx = curve(x);
    let row = |k| paper_noise(i, k) * (1. - tx) + paper_noise(i + 1, k) * tx;
    let ty = curve(y);
    row(j) * (1. - ty) + row(j + 1) * ty
}

#[inline]
fn fiber_acceptance(grain: f32, x: usize, y: usize) -> f32 {
    let paper = paper_noise(x, y);
    1. - grain * paper * paper
}

// Both the wet imprint and pigment left when it settles obey the same cap.
#[inline]
fn acceptance(b: &Brush, texture: &[u8], x: usize, y: usize) -> f32 {
    if !texture.is_empty() {
        let i = (y % b.texture_height) * b.texture_width + x % b.texture_width;
        1. - b.grain * (1. - texture[i] as f32 / 255.)
    } else if b.shape == Shape::Fiber && b.grain > 0. {
        fiber_acceptance(b.grain, x, y)
    } else {
        1.
    }
}

// Smoothly varying bundles sampled in brush space. Limit the bundle frequency
// to the diameter of this stroke so thin bristles cannot alias into a grid.
// The random knot values are fixed for a stroke. Cache both scales without
// quantizing the interpolation coordinate or the light across the fibres.
struct Fibers {
    count: f32,
    shift: i32,
    knots: Vec<[f32; 2]>,
}

impl Fibers {
    fn new(seed: u32, count: f32) -> Self {
        // pixel_edge <= 1 and |v| <= 2 in the accepted brush fringe.
        // Include +/-0.28 for the relief and one upper interpolation knot.
        let shift = (0.5 * count).ceil() as i32 + 1;
        let last = (1.5 * count).ceil() as i32 + 2;
        let knots = (-shift..=last)
            .map(|i| {
                let phase = (i as u32).wrapping_mul(7919);
                [random(seed ^ phase), random((seed ^ 0xfade) ^ phase)]
            })
            .collect();
        Self {
            count,
            shift,
            knots,
        }
    }

    #[inline]
    fn load(&self, coord: f32, channel: usize) -> f32 {
        let i = coord.floor();
        let f = coord - i;
        let k = (i as i32 + self.shift) as usize;
        let a = self.knots[k][channel];
        let b = self.knots[k + 1][channel];
        a + (b - a) * (f * f * (3. - 2. * f))
    }
}

fn distance(a: Point, b: Point) -> f32 {
    (a[0] - b[0]).hypot(a[1] - b[1])
}

// Decisions about temporary storage use the clipped path on the original
// surface, before a worker narrows the clip to its own rows.
fn pixel_area((l, t, r, b): Rect) -> usize {
    r.saturating_sub(l).saturating_mul(b.saturating_sub(t))
}

// A long diagonal can touch a small fraction of its bounding rectangle. Allocate
// only visited blocks in that case, while keeping small strokes contiguous.
const BLOCK: usize = 64;
const DENSE_LIMIT: usize = 1_048_576;
enum Coverage {
    Dense {
        data: Vec<f32>,
        stride: usize,
    },
    Sparse {
        blocks: Vec<Option<Box<[f32]>>>,
        cols: usize,
        height: usize,
    },
}
impl Coverage {
    fn new(width: usize, height: usize, footprint: Rect) -> Self {
        // Dividing a sparse path into rows must not make each fragment
        // dense. Select the layout from the original path extent.
        if pixel_area(footprint) <= DENSE_LIMIT {
            Self::Dense {
                data: vec![0.; width * height],
                stride: width,
            }
        } else {
            let cols = width.div_ceil(BLOCK);
            Self::Sparse {
                blocks: vec![None; cols * height.div_ceil(BLOCK)],
                cols,
                height,
            }
        }
    }

    #[inline]
    fn at(&mut self, x: usize, y: usize) -> &mut f32 {
        match self {
            Self::Dense { data, stride } => &mut data[y * *stride + x],
            Self::Sparse {
                blocks,
                cols,
                height,
            } => {
                let slot = &mut blocks[(y / BLOCK) * *cols + x / BLOCK];
                let buf = slot.get_or_insert_with(|| {
                    // Narrow tile bands must not each allocate a full block
                    // of coverage for rows owned by neighbouring workers.
                    let rows = (*height - y / BLOCK * BLOCK).min(BLOCK);
                    vec![0.; BLOCK * rows].into_boxed_slice()
                });
                &mut buf[(y % BLOCK) * BLOCK + x % BLOCK]
            }
        }
    }
}

struct Stroke<'a> {
    brush: &'a Brush,
    tip: &'a [u8],
    texture: &'a [u8],
    secondary: Option<Pixel>,
    lock: bool,
    rgb: Pixel,
    opacity: f32,
    seed: u32,
    length: f32,
    carried: Pixel,
    fibers: Option<Fibers>,
    // Per-stroke coverage is distinct from the opacity of the entire stroke.
    coverage: Coverage,
    origin: (usize, usize),
}

impl Stroke<'_> {
    // A wash dries once per path, not once per imprint. Put some of its original
    // pigment back into the partially covered fringe. Interior overlaps stay thin.
    fn settle(&self, s: &mut Surface) {
        let b = self.brush;
        if b.pooling == 0. || b.wet == 1. {
            return;
        }
        let mut deposit = |left: usize, top: usize, stride: usize, data: &[f32]| {
            let area = (left, top, left + stride, top + data.len() / stride);
            s.finish_rows(area, |x, y, row| {
                let offset = (y - top) * stride + x - left;
                for (j, (pixel, &density)) in row.iter_mut().zip(&data[offset..]).enumerate() {
                    let edge = 4. * density * (1. - density);
                    if edge > 0. {
                        let amount = self.opacity
                            * b.pooling
                            * 0.65
                            * edge
                            * acceptance(b, self.texture, x + j, y);
                        *pixel = blend(*pixel, scale(self.rgb, amount), b.mode, self.lock);
                    }
                }
            });
        };
        let (x, y) = self.origin;
        match &self.coverage {
            Coverage::Dense { data, stride } => deposit(x, y, *stride, data),
            Coverage::Sparse { blocks, cols, .. } => {
                for (i, block) in blocks.iter().enumerate() {
                    if let Some(data) = block {
                        deposit(x + (i % cols) * BLOCK, y + (i / cols) * BLOCK, BLOCK, data);
                    }
                }
            }
        }
    }

    fn stamp(&mut self, s: &mut Surface, tip: Imprint) {
        let b = self.brush;
        let mut pigment = self.rgb;
        if b.wet > 0. {
            // Read the whole neighbourhood before writing any tile of this imprint.
            let mut picked = CLEAR;
            tip.samples(s.w, s.h, |x, y| {
                let q = s.pixel(x, y);
                for c in 0..4 {
                    picked[c] += q[c] / 9.;
                }
            });
            if tip.first {
                self.carried = picked;
            }
            let a = self.carried[3];
            if b.wet == 1. {
                // Smearing a transparent edge must not create opaque paint from a
                // vanishingly small residual color.
                pigment = self.carried;
            } else if a > 1e-6 {
                let picked = scale(self.carried, 1. / a);
                pigment = lerp(self.rgb, picked, b.wet);
                // Bias wet mixing toward darker component colors. The difference
                // between linear light and squared root-space mixing is w(1-w)(a-b)^2.
                if b.pigment > 0. {
                    for j in 0..3 {
                        let diff = self.rgb[j].sqrt() - picked[j].max(0.).sqrt();
                        pigment[j] =
                            (pigment[j] - b.pigment * b.wet * (1. - b.wet) * diff * diff).max(0.);
                    }
                }
            }
            self.carried = lerp(self.carried, picked, b.pickup);
        }
        if b.variation > 0. {
            let f = 1. + (random(tip.id.wrapping_add(4)) - 0.5) * b.variation;
            for c in &mut pigment[0..3] {
                *c = (*c * f).min(1.);
            }
        }
        // Dispatch once per imprint. Ordinary source-over has no texture
        // fetch, colour ramp or mode switch in its inner loop.
        if b.mode == Mode::Normal
            && !self.lock
            && b.wicking == 0.
            && self.secondary.is_none()
            && self.texture.is_empty()
        {
            if b.shape == Shape::Fiber {
                self.deposit::<true, true>(s, tip, pigment);
            } else {
                self.deposit::<true, false>(s, tip, pigment);
            }
        } else {
            self.deposit::<false, false>(s, tip, pigment);
        }
    }

    fn deposit<const NORMAL: bool, const FIBER: bool>(
        &mut self,
        s: &mut Surface,
        tip: Imprint,
        pigment: Pixel,
    ) {
        let b = self.brush;
        let Imprint {
            bounds,
            cos,
            sin,
            half_y,
            r,
            flow,
            travel,
            ..
        } = tip;
        let pixel_edge = tip.pixel_edge();
        let fibers = if NORMAL && !FIBER {
            None
        } else {
            self.fibers.as_ref()
        };
        let resolved = fibers.map_or(0., |f| (2. * half_y / f.count).min(1.));
        let light = 0.82 * cos - 0.57 * sin;
        let relief = if b.relief > 0. && b.wet < 1. {
            b.relief
                * resolved
                * (half_y / 6.).min(1.)
                * (1. - b.depletion * travel / self.length.max(1.))
        } else {
            0.
        };
        let shape = if FIBER { &Shape::Fiber } else { &b.shape };
        let grain = b.grain;
        let coverage = &mut self.coverage;
        let alpha = if b.pooling > 0. && b.wet != 1. {
            self.opacity * (1. - 0.5 * b.pooling)
        } else {
            self.opacity
        };
        s.imprint(bounds, |x, y, row| {
            for (j, pix) in row.iter_mut().enumerate() {
                let (u, v, d) = tip.distance(x + j, y, shape);
                if d > 1. + pixel_edge {
                    continue;
                }
                // Modulate the fringe inside the recorded footprint, so the
                // bounds used by replay and partial redraw remain conservative.
                let d = if !NORMAL && b.wicking > 0. && d > 0.46 {
                    let paper = 0.58 * paper_field(x + j, y, 11)
                        + 0.32 * paper_field(x + j, y, 4)
                        + 0.10 * paper_noise(x + j, y);
                    d + (d - 0.46) * b.wicking * (paper * 0.74 - 0.19)
                } else {
                    d
                };
                let mut ridge = 0.;
                let mut strength =
                    ((1. + pixel_edge - d) / (1. - b.hardness + 2. * pixel_edge)).clamp(0., 1.);
                if *shape == Shape::Tip {
                    if d >= 1. {
                        continue;
                    }
                    let tx = (((u + 1.) * 0.5 * b.tip_width as f32) as usize).min(b.tip_width - 1);
                    let ty =
                        (((v + 1.) * 0.5 * b.tip_height as f32) as usize).min(b.tip_height - 1);
                    strength *= self.tip[ty * b.tip_width + tx] as f32 / 255.;
                }
                if *shape == Shape::Bristle {
                    let strand = ((v + 1.) * 0.5 * b.bristles as f32) as i32 as u32;
                    let load = random(self.seed ^ strand.wrapping_mul(7919));
                    strength *= (load * 1.6 - 0.28).clamp(0., 1.);
                } else if let Some(profile) = fibers {
                    let at = (v + 1.) * 0.5 * profile.count;
                    let fine = profile.load(at, 0);
                    let coarse = profile.load(at * 0.31, 1);
                    let load = (1.56 * fine + 0.48 * coarse - 0.46).clamp(0.04, 1.);
                    strength *= 0.56 + resolved * (load - 0.56);
                    if relief != 0. {
                        // A slope across a continuous bundle catches light from
                        // upper left. Project it onto the brush normal, keeping
                        // highlights fixed to canvas space on a turning stroke.
                        let slope = profile.load(at + 0.28, 0) - profile.load(at - 0.28, 0);
                        ridge = (2.5 * slope * light).clamp(-1., 1.) * relief;
                    }
                }
                let mut alpha = alpha;
                if FIBER || (!NORMAL && (!self.texture.is_empty() || b.shape == Shape::Fiber)) {
                    if FIBER {
                        alpha *= fiber_acceptance(grain, x + j, y);
                    } else {
                        alpha *= acceptance(b, self.texture, x + j, y);
                    }
                    if alpha <= 0. {
                        continue;
                    }
                } else if grain > 0. {
                    strength *= 1. - grain * paper_noise(x + j, y);
                }
                let mut a = (strength * flow * r.min(0.5) * 2.).clamp(0., 1.);
                if a <= 0. {
                    continue;
                }
                if alpha < 1. {
                    let entry = coverage.at(x + j - self.origin.0, y - self.origin.1);
                    let old = *entry;
                    *entry = old + (1. - old) * a;
                    a = (*entry - old) * alpha / (1. - old * alpha).max(1e-7);
                }
                let mut paint = if NORMAL {
                    pigment
                } else if let Some(other) = self.secondary {
                    let side = ((v + 1.) * 0.5).clamp(0., 1.);
                    lerp(pigment, other, side * (1. - b.wet))
                } else {
                    pigment
                };
                if ridge != 0. {
                    for channel in &mut paint[..3] {
                        *channel = if ridge > 0. {
                            *channel + (1. - *channel) * 0.37 * ridge * ridge
                        } else {
                            *channel * (1. + 0.50 * ridge)
                        };
                    }
                }
                let src = scale(paint, a);
                *pix = if NORMAL {
                    blend(*pix, src, Mode::Normal, false)
                } else {
                    blend(*pix, src, b.mode, self.lock)
                };
            }
        });
    }
}

#[derive(Clone, Copy)]
struct Imprint {
    bounds: Rect,
    cx: f32,
    cy: f32,
    half_x: f32,
    half_y: f32,
    sin: f32,
    cos: f32,
    r: f32,
    id: u32,
    flow: f32,
    travel: f32,
    first: bool,
}

impl Imprint {
    #[inline]
    fn pixel_edge(&self) -> f32 {
        (0.5 / self.half_y).min(1.)
    }

    #[inline]
    fn distance(&self, x: usize, y: usize, shape: &Shape) -> (f32, f32, f32) {
        let dx = x as f32 + 0.5 - self.cx;
        let dy = y as f32 + 0.5 - self.cy;
        let u = (self.cos * dx + self.sin * dy) / self.half_x;
        let v = (self.cos * dy - self.sin * dx) / self.half_y;
        let d = match shape {
            Shape::Flat | Shape::Tip => u.abs().max(v.abs()),
            _ => (u * u + v * v).sqrt(),
        };
        (u, v, d)
    }
    fn samples(&self, w: usize, h: usize, mut visit: impl FnMut(usize, usize)) {
        for j in -1..=1 {
            for i in -1..=1 {
                let x = self.cx + self.half_x * i as f32 * 0.4;
                let y = self.cy + self.half_y * j as f32 * 0.4;
                if x >= 0. && y >= 0. && x < w as f32 && y < h as f32 {
                    visit(x as usize, y as usize)
                }
            }
        }
    }
}

/// Binary records: point count (u32 LE), size (f32 LE), RGBA8, seed (u32 LE), then points.
/// A record is independent of input chunking or surrounding strokes.
// Parse each stored trajectory once. Parallel bands share the original sample bytes.
struct Path<'a> {
    data: &'a [u8],
    area: Rect,
    length: f32,
    size: f32,
    opacity: f32,
    rgb: Pixel,
    seed: u32,
}

impl<'a> Path<'a> {
    // Bound speculative geometry walks, including multiple tips at the
    // minimum step. Never truncate the actual paint operation.
    fn estimated_tips(&self, b: &Brush) -> f32 {
        (self.length / MIN_STEP + 1.) * b.tips as f32
    }

    fn long_path(&self, b: &Brush) -> bool {
        self.estimated_tips(b) > 16_384.
    }

    // Replay and both dependency walks must agree on spacing, pressure,
    // scatter, multiple tips, and the exact same floating-point sample locations.
    fn imprints(&self, b: &Brush, emit: impl FnMut(Imprint)) -> usize {
        self.in_rows(b, (f32::NEG_INFINITY, f32::INFINITY), emit)
    }

    fn in_rows(&self, b: &Brush, rows: (f32, f32), mut emit: impl FnMut(Imprint)) -> usize {
        let data = self.data;
        let first = point(data);
        let n = data.len() / POINT_BYTES;
        let mut count = 0u32;
        let mut dab = |p: Point, heading: f32, speed: f32, travel: f32| {
            let pressure = p[2].powf(b.pressure_gamma);
            let mut diam =
                self.size * (1. - b.pressure_size * (1. - pressure)) * (1. - b.velocity * speed);
            if b.taper > 0. && self.length > 0. {
                let t = travel.min(self.length - travel).max(0.) / (self.length * b.taper);
                diam *= t.min(1.).sqrt();
            }
            let base = self.seed.wrapping_add(count.wrapping_mul(37));
            let spacing = if b.shape == Shape::Fiber {
                b.spacing * (0.72 + 0.56 * random(base.wrapping_add(173)))
            } else {
                b.spacing
            };
            let step = (diam * spacing).max(MIN_STEP);
            count += 1;
            if diam < 0.01 || pressure <= 0. || self.opacity == 0. || p[1] < rows.0 || p[1] > rows.1
            {
                return step;
            }
            let inclination = p[4].hypot(p[5]).min(1.) * b.tilt;
            let mut angle = b.angle.to_radians() + p[6].to_radians();
            if b.follow {
                angle += heading;
            }
            if inclination > 0. {
                angle += p[5].atan2(p[4]) * inclination;
            }
            let flow = b.flow
                * (1. - b.pressure_flow * (1. - pressure))
                * (1. - b.depletion * travel / self.length.max(1.));
            for k in 0..b.tips {
                let id = base.wrapping_add(5 * k);
                let r = diam * 0.5 * (1. - b.jitter * random(id));
                let spread = b.scatter * diam;
                let cx = p[0] + spread * (2. * random(id.wrapping_add(1)) - 1.);
                let cy = p[1] + spread * (2. * random(id.wrapping_add(2)) - 1.);
                let (sin, cos) =
                    (angle + b.jitter * (random(id.wrapping_add(3)) - 0.5) * 2.).sin_cos();
                let half_x = r.max(0.35);
                let half_y = (half_x * b.aspect * (1. - 0.8 * inclination)).max(0.35);
                let ex = cos.abs() * half_x + sin.abs() * half_y + 1.;
                let ey = sin.abs() * half_x + cos.abs() * half_y + 1.;
                let bounds = (
                    (cx - ex) as usize,
                    (cy - ey) as usize,
                    (cx + ex).ceil() as usize,
                    (cy + ey).ceil() as usize,
                );

                emit(Imprint {
                    bounds,
                    cx,
                    cy,
                    half_x,
                    half_y,
                    sin,
                    cos,
                    r,
                    id,
                    flow,
                    travel,
                    first: count == 1 && k == 0,
                });
            }
            step
        };
        let heading = |a: Point, b: Point| (b[1] - a[1]).atan2(b[0] - a[0]);
        let speed = |a: Point, b: Point| {
            let rate = distance(a, b) / (b[3] - a[3]).max(0.0001);
            rate / (800. + rate)
        };
        let second = if n > 1 {
            point(&data[POINT_BYTES..])
        } else {
            first
        };
        let mut step = dab(first, heading(first, second), speed(first, second), 0.);
        let mut along = 0.;
        let mut a = first;
        for bytes in data.as_chunks::<POINT_BYTES>().0.iter().skip(1) {
            let end = point(bytes);
            let d = distance(a, end);
            if d > 0. {
                let angle = heading(a, end);
                let v = speed(a, end);
                while step <= d {
                    let u = step / d;
                    let mut p: Point = std::array::from_fn(|i| a[i] + (end[i] - a[i]) * u);
                    p[2] = p[2].clamp(0., 1.);
                    step += dab(p, angle, v, along + step);
                }
                step -= d;
                along += d;
            }
            a = end;
        }

        count as usize
    }

    fn read(buf: &mut &'a [u8], s: &Surface, b: &Brush) -> Result<Self, String> {
        if buf.len() < 16 {
            return Err("short stroke header".into());
        }
        let n = u32::from_le_bytes(buf[0..4].try_into().unwrap()) as usize;
        let size = f32::from_le_bytes(buf[4..8].try_into().unwrap());
        let opacity = b.opacity * buf[11] as f32 / 255.;
        let rgb = [decode(buf[8]), decode(buf[9]), decode(buf[10]), 1.];
        let seed = u32::from_le_bytes(buf[12..16].try_into().unwrap());
        *buf = &buf[16..];
        if n == 0 || n > 1_000_000 || n * POINT_BYTES > buf.len() || !(0.01..=4096.).contains(&size)
        {
            return Err("invalid stroke length or diameter".into());
        }
        let (data, tail) = buf.split_at(n * POINT_BYTES);
        *buf = tail;
        let first = point(data);
        let mut last = first;
        let mut length = 0.;
        let (mut l, mut t, mut r, mut bot) = (first[0], first[1], first[0], first[1]);
        for bytes in data.as_chunks::<POINT_BYTES>().0 {
            let p = point(bytes);
            if !p.iter().all(|v| v.is_finite() && v.abs() <= 1e7)
                || !(0.0..=1.).contains(&p[2])
                || p[3] < last[3]
                || p[3] < 0.
                || p[4].abs() > 1.
                || p[5].abs() > 1.
            {
                return Err("invalid point: check coordinates, pressure, time and tilt".into());
            }
            length += distance(last, p);
            l = l.min(p[0]);
            r = r.max(p[0]);
            t = t.min(p[1]);
            bot = bot.max(p[1]);
            last = p;
        }
        if length > 1e6 {
            return Err("stroke exceeds 1,000,000 px".into());
        }
        let pad = b.padding(size);
        let (x0, y0, x1, y1) = s.bounds((
            (l - pad) as usize,
            (t - pad) as usize,
            (r + pad).ceil() as usize,
            (bot + pad).ceil() as usize,
        ));
        Ok(Self {
            data,
            area: (x0, y0, x1, y1),
            length,
            size,
            opacity,
            rgb,
            seed,
        })
    }
}

#[derive(Clone, Copy)]
pub struct Batch<'a> {
    pub brush: &'a Brush,
    pub tip: &'a [u8],
    pub lock: bool,
    pub texture: &'a [u8],
    pub selection: Option<&'a [u8]>,
}

pub(crate) type Packet<'a> = (Batch<'a>, &'a [u8]);
pub(crate) const SERIES_LIMIT: usize = 256;
type Recorder<'a> = dyn FnMut(&Surface, Rect) + 'a;

struct OrderedPath<'a> {
    batch: Batch<'a>,
    path: Path<'a>,
    secondary: Option<Pixel>,
}

// Reused by one painter. The footprint is an output for the recorder only.
// Keep Path::area unchanged for pickup dependencies and tile ownership.
#[derive(Default)]
struct StrokeScratch {
    selected: Vec<Pixel>,
    painted: Rect,
}

impl StrokeScratch {
    fn include(&mut self, (l, t, r, b): Rect) {
        let (x, y, u, v) = self.painted;
        self.painted = (x.min(l), y.min(t), u.max(r), v.max(b));
    }
}

impl OrderedPath<'_> {
    // A row worker replays the trajectory, including any lifted points.
    // Bound redundant walks independently of the original record's byte size.
    fn can_repeat(&self) -> bool {
        let p = &self.path;
        // Dry rows can elide distant tips. The recording and dependency
        // prepasses visit them all and use a tighter limit.
        p.data.len() <= REPEAT_POINTS * POINT_BYTES && p.estimated_tips(self.batch.brush) <= 32_768.
    }

    fn paint(&self, s: &mut Surface, scratch: &mut StrokeScratch, record: bool) -> usize {
        self.batch
            .paint(s, &self.path, self.secondary, scratch, record)
    }

    // Called only for a singleton wave on a full, unmasked surface. A dry
    // wash can keep the original imprint order independently in each row.
    // Even zero pickup on a wet brush still reads the first sample.
    fn record_rows(&self, s: &mut Surface, scratch: &mut StrokeScratch) -> Option<usize> {
        // One unit of work per band. Smaller jobs cost more CPU for only
        // marginal latency gains on short paths. See docs/CORE_EXECUTION.md.
        const GRAIN: usize = 131_072;
        let b = self.batch.brush;
        let p = &self.path;
        let (x, y, r, bottom) = p.area;
        if b.wet != 0.
            || p.opacity == 0.
            || y >= bottom
            || y / s.side == (bottom - 1) / s.side
            || pixel_area(p.area) > DENSE_LIMIT
            || p.data.len() > REPEAT_POINTS * POINT_BYTES
            || p.long_path(b)
        {
            return None;
        }
        let estimate = p.size * (p.size + p.length / b.spacing) * b.aspect * b.tips as f32;
        if estimate < GRAIN as f32 {
            return None;
        }

        // Charge clipped stamp rectangles, not the path's padded box.
        // The prepass also gives the recorder a single footprint and count
        // even for repeated tips and points lifted off the canvas.
        scratch.painted = (r, bottom, x, y);
        let mut work = 0_usize;
        let count = p.imprints(b, |tip| {
            scratch.include(tip.bounds);
            let (l, t, u, v) = s.bounds(tip.bounds);
            work = work.saturating_add(u.saturating_sub(l) * v.saturating_sub(t));
        });
        if work == 0 {
            // A lifted or fully clipped stroke still owns its recorded step.
            return Some(count);
        }
        let (_, top, _, end) = s.bounds(scratch.painted);
        let jobs = (work / GRAIN).min(rayon::current_num_threads());
        if jobs < 2
            || count * b.tips as usize > 1024
            || top >= end
            || top / s.side == (end - 1) / s.side
        {
            return None;
        }
        s.parallel_rows(top, end, jobs, |band| {
            self.paint(band, &mut StrokeScratch::default(), false)
        });
        Some(count)
    }
}

impl Batch<'_> {
    fn paint(
        &self,
        s: &mut Surface,
        path: &Path<'_>,
        secondary: Option<Pixel>,
        scratch: &mut StrokeScratch,
        record: bool,
    ) -> usize {
        let Self {
            brush: b,
            tip,
            lock,
            texture,
            selection,
        } = *self;
        let Path {
            area,
            length,
            size,
            opacity,
            rgb,
            seed,
            ..
        } = *path;
        let (x0, y0, x1, y1) = s.bounds(area);
        if x0 >= x1 || y0 >= y1 || opacity == 0. {
            scratch.painted = Rect::default();
            return 0;
        }
        if record {
            // Reversed bounds denote an empty mark, which still owns a step.
            // A feathered selection can revisit the full path on completion.
            scratch.painted = if selection.is_some() {
                area
            } else {
                (x1, y1, x0, y0)
            };
        }
        // A feathered mask is applied after EACH stroke, including wet pickup.
        // For small marks reuse a contiguous row-major buffer. Bound its
        // size for long diagonals by falling back to the sparse copy-on-write path.
        let area = (x0, y0, x1, y1);
        let mut before = None;
        if selection.is_some() {
            // All bands of a selected path must agree on the snapshot cost.
            if pixel_area(path.area) > 65_536 {
                before = Some(s.clone());
            } else {
                s.capture(area, &mut scratch.selected);
            }
        }
        let mut stroke = Stroke {
            brush: b,
            tip,
            texture,
            secondary,
            lock,
            rgb,
            opacity,
            seed,
            length,
            carried: CLEAR,
            fibers: (b.shape == Shape::Fiber)
                .then(|| Fibers::new(seed, (size * b.aspect * 0.67).clamp(1., b.bristles as f32))),
            coverage: if opacity < 1.
                || b.pooling > 0.
                || !texture.is_empty()
                || (b.shape == Shape::Fiber && b.grain > 0.)
            {
                Coverage::new(x1 - x0, y1 - y0, path.area)
            } else {
                Coverage::new(0, 0, Rect::default())
            },
            origin: (x0, y0),
        };
        // Always advance spacing, pressure and seed even on other rows.
        // Wet pickup and recording both observe off-band imprints.
        let rows = if !record && b.wet == 0. {
            let pad = b.padding(size);
            (y0 as f32 - pad, y1 as f32 + pad)
        } else {
            (f32::NEG_INFINITY, f32::INFINITY)
        };
        let dabs = path.in_rows(b, rows, |tip| {
            // The exact stamp rectangles include tilt, jitter, pressure and
            // scatter. Settling only deposits on already covered pixels.
            if record {
                scratch.include(tip.bounds);
            }
            stroke.stamp(s, tip);
        });
        stroke.settle(s);
        if let Some(mask) = selection {
            if let Some(prior) = before {
                s.mix_selection(&prior, mask, false, false, 1.);
            } else {
                let width = s.w;
                s.finish_rows(area, |x, y, row| {
                    let offset = (y - y0) * (x1 - x0) + x - x0;
                    let weights = &mask[y * width + x..];
                    for (j, pix) in row.iter_mut().enumerate() {
                        if weights[j] != 255 {
                            *pix =
                                lerp(scratch.selected[offset + j], *pix, weights[j] as f32 / 255.);
                        }
                    }
                });
            }
        }
        dabs
    }

    fn setup(&self, s: &Surface) -> Result<Option<Pixel>, String> {
        self.brush.validate(self.tip, self.texture)?;
        if self.selection.is_some_and(|mask| mask.len() != s.w * s.h) {
            return Err("invalid selection".into());
        }
        Ok(self
            .brush
            .secondary
            .map(|[r, g, b]| [decode(r), decode(g), decode(b), 1.]))
    }

    // Each tile records the first free wave after its last writer. This
    // orders every pair of intersecting paths, including wet pickups. The
    // display recorder also needs consecutive paths and a sampling margin.
    pub(crate) fn schedule(
        s: &mut Surface,
        packets: &[Packet<'_>],
        parallel: bool,
        margin: usize,
        mut observe: Option<&mut Recorder<'_>>,
    ) -> Result<usize, String> {
        let mut scratch = StrokeScratch::default();
        let ordered = observe.is_some();
        let mut dabs = 0;
        if !parallel
            // A recorder can submit just one large wash to yield between
            // expensive strokes. Even that single path may span many rows.
            || (!ordered && packets.iter().map(|p| p.1.len()).sum::<usize>() < 1024)
            || !s.can_split_rows()
            || s.clip != (0, 0, s.w, s.h)
            || s.tiles.len() > 8192
            || packets.iter().any(|p| p.0.selection.is_some())
        {
            for &(batch, mut buf) in packets {
                let secondary = batch.setup(s)?;
                while !buf.is_empty() {
                    let path = Path::read(&mut buf, s, batch.brush)?;
                    dabs += batch.paint(s, &path, secondary, &mut scratch, ordered);
                    if let Some(record) = &mut observe {
                        record(s, scratch.painted);
                    }
                }
            }
            return Ok(dabs);
        }

        use rayon::prelude::*;

        let (side, cols, w, h) = (s.side, s.cols, s.w, s.h);
        let limit = (rayon::current_num_threads() * 2).min(16);
        let mut local = Vec::new();
        let mut queue = Vec::new();
        let mut available = vec![0_usize; s.tiles.len()];
        let mut last_wave = 0;
        let tile_rows = |(l, t, r, b): Rect| {
            let (x, y) = (
                l.saturating_sub(margin) / side,
                t.saturating_sub(margin) / side,
            );
            let end = (r + margin).min(w).div_ceil(side);
            (y..(b + margin).min(h).div_ceil(side)).map(move |j| j * cols + x..j * cols + end)
        };
        let mut paint = |s: &mut Surface, paths: &[(usize, OrderedPath<'_>)]| {
            if let [(_, job)] = paths {
                let Some(record) = &mut observe else {
                    return job.paint(s, &mut scratch, false);
                };
                let count = job
                    .record_rows(s, &mut scratch)
                    .unwrap_or_else(|| job.paint(s, &mut scratch, true));
                record(s, scratch.painted);
                count
            } else {
                while local.len() < paths.len() {
                    local.push((Surface::empty(s.w, s.h, side), StrokeScratch::default()));
                }
                let slots = &mut local[..paths.len()];
                let exchange = |s: &mut Surface, slots: &mut [(Surface, StrokeScratch)]| {
                    for ((_, job), (layer, _)) in paths.iter().zip(slots) {
                        for row in tile_rows(job.path.area) {
                            s.tiles[row.clone()].swap_with_slice(&mut layer.tiles[row]);
                        }
                    }
                };
                exchange(s, slots);
                let count: usize = slots
                    .par_iter_mut()
                    .zip(paths)
                    .map(|((layer, patch), (_, job))| job.paint(layer, patch, ordered))
                    .sum();
                exchange(s, slots);
                if let Some(record) = &mut observe {
                    for (_, patch) in slots {
                        record(s, patch.painted);
                    }
                }
                count
            }
        };
        let mut flush = |s: &mut Surface, queue: &mut Vec<(usize, OrderedPath<'_>)>| {
            if !ordered {
                queue.sort_unstable_by_key(|entry| entry.0);
            }
            for wave in queue.chunk_by(|a, b| a.0 == b.0) {
                for chunk in wave.chunks(limit) {
                    dabs += paint(s, chunk);
                }
            }
            queue.clear();
        };
        // Match streaming playback even on a corrupt packet. Completed
        // paths belong to the surface and the recorder before we report
        // an error in the next path, independent of the queue length.
        for &(batch, mut buf) in packets {
            let secondary = batch.setup(s).inspect_err(|_| flush(s, &mut queue))?;
            while !buf.is_empty() {
                let mut path =
                    Path::read(&mut buf, s, batch.brush).inspect_err(|_| flush(s, &mut queue))?;
                if path.area.0 >= path.area.2 || path.area.1 >= path.area.3 {
                    path.area = (0, 0, 0, 0);
                }
                if queue.len() == SERIES_LIMIT {
                    flush(s, &mut queue);
                    last_wave = 0;
                    available.fill(0);
                }
                let mut wave = if ordered { last_wave } else { 0 };
                for row in tile_rows(path.area) {
                    if let Some(&last) = available[row].iter().max() {
                        wave = wave.max(last);
                    }
                }
                for row in tile_rows(path.area) {
                    available[row].fill(wave + 1);
                }
                last_wave = wave;
                queue.push((
                    wave,
                    OrderedPath {
                        batch,
                        path,
                        secondary,
                    },
                ));
            }
        }
        flush(s, &mut queue);
        Ok(dabs)
    }

    pub fn run(&self, s: &mut Surface, buf: &[u8], parallel: bool) -> Result<usize, String> {
        Self::series(s, &[(*self, buf)], parallel)
    }

    /// Dry pigment depends only on earlier paint at the same pixel. A change
    /// of brush does not invalidate that property. Wet pickup and replay
    /// callbacks use ordered paths instead, since they can read across bands.
    pub(crate) fn series(
        s: &mut Surface,
        packets: &[Packet<'_>],
        parallel: bool,
    ) -> Result<usize, String> {
        if !parallel || !s.can_split_rows() {
            return Self::schedule(s, packets, false, 0, None);
        }
        let dry = |p: &Packet<'_>| p.0.brush.wet == 0.;
        if packets.iter().any(|p| !dry(p)) {
            // One wet dab must not serialize a long, independent dry wash.
            // Keep short interleaved marks in the same dependency schedule.
            let (mut begin, mut next, mut dabs) = (0, 0, 0);
            for run in packets.chunk_by(|a, b| dry(a) == dry(b)) {
                if run.len() >= 16 && dry(&run[0]) {
                    if begin != next {
                        dabs += Self::schedule(s, &packets[begin..next], parallel, 0, None)?;
                    }
                    dabs += Self::dry(s, run)?;
                    begin = next + run.len();
                }
                next += run.len();
            }
            return Ok(dabs + Self::schedule(s, &packets[begin..], parallel, 0, None)?);
        }
        // A single brush packet can already contain a full band of dry
        // strokes. Use the same parsing threshold as a mixed-brush run.
        if packets.iter().map(|p| p.1.len()).sum::<usize>() < 1024 {
            return Self::schedule(s, packets, false, 0, None);
        }
        Self::dry(s, packets)
    }

    fn dry(s: &mut Surface, packets: &[Packet<'_>]) -> Result<usize, String> {
        let mut dabs = 0;
        let mut paths = Vec::new();
        // Keep preparation bounded independently of the total recording length.
        for &(batch, mut buf) in packets {
            let secondary = batch.setup(s).inspect_err(|_| {
                Self::dry_rows(s, &paths);
            })?;
            while !buf.is_empty() {
                let path = Path::read(&mut buf, s, batch.brush).inspect_err(|_| {
                    Self::dry_rows(s, &paths);
                })?;
                if path.area.0 < path.area.2 && path.area.1 < path.area.3 && path.opacity != 0. {
                    let job = OrderedPath {
                        batch,
                        path,
                        secondary,
                    };
                    if job.can_repeat() {
                        paths.push(job);
                    } else {
                        dabs += Self::dry_rows(s, &paths);
                        paths.clear();
                        dabs += job.paint(s, &mut StrokeScratch::default(), false);
                    }
                }
                if paths.len() == 16384 {
                    dabs += Self::dry_rows(s, &paths);
                    paths.clear();
                }
            }
        }
        Ok(dabs + Self::dry_rows(s, &paths))
    }

    fn dry_rows(s: &mut Surface, paths: &[OrderedPath<'_>]) -> usize {
        // Short paths often form a single horizontal strip. Charge each
        // worker at least a tile of estimated paint, and never create
        // workers for rows outside the clipped paths.
        let (mut top, mut bottom, mut area) = (s.h, 0, 0_usize);
        for job in paths {
            let (_, y, _, b) = job.path.area;
            top = top.min(y);
            bottom = bottom.max(b);
            area = area.saturating_add(pixel_area(job.path.area));
        }
        let jobs = (area / (s.side * s.side)).min(2 * rayon::current_num_threads());
        if paths.len() < 16 || jobs < 2 || top / s.side == (bottom - 1) / s.side {
            let mut scratch = StrokeScratch::default();
            return paths
                .iter()
                .map(|job| job.paint(s, &mut scratch, false))
                .sum();
        }
        s.parallel_rows(top, bottom, jobs, |band| {
            let mut scratch = StrokeScratch::default();
            let mut count = 0;
            for job in paths {
                let (_, top, _, bottom) = job.path.area;
                if top < band.clip.3 && bottom > band.clip.1 {
                    let n = job.paint(band, &mut scratch, false);
                    // Report a crossing stroke's imprints exactly once.
                    if top >= band.clip.1 {
                        count += n;
                    }
                }
            }
            count
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn batch(brush: &Brush) -> Batch<'_> {
        Batch {
            brush,
            tip: &[],
            lock: false,
            texture: &[],
            selection: None,
        }
    }
    fn test_brush() -> Brush {
        Brush {
            shape: Shape::Bristle,
            pigment: 0.,
            pooling: 0.,
            relief: 0.,
            wicking: 0.,
            mode: Mode::Normal,
            opacity: 0.65,
            flow: 0.32,
            hardness: 0.8,
            spacing: 0.1,
            aspect: 0.7,
            angle: 12.,
            follow: true,
            pressure_size: 0.8,
            pressure_flow: 0.4,
            pressure_gamma: 1.,
            velocity: 0.,
            tilt: 0.,
            taper: 0.,
            scatter: 0.05,
            jitter: 0.1,
            grain: 0.47,
            bristles: 18,
            tips: 2,
            wet: 0.7,
            pickup: 0.2,
            depletion: 0.1,
            variation: 0.15,
            tip_width: 0,
            tip_height: 0,
            texture_width: 0,
            texture_height: 0,
            secondary: None,
        }
    }
    fn example() -> Vec<u8> {
        let mut data = 3u32.to_le_bytes().to_vec();
        data.extend(22f32.to_le_bytes());
        data.extend([110, 200, 88, 255]);
        data.extend(798u32.to_le_bytes());
        for val in [
            1f32, 7., 0.3, 0., 0., 0., 0., 80., 96., 1., 0.2, 0., 0., 0., 122., 51., 0.5, 0.4, 0.,
            0., 0.,
        ] {
            data.extend(val.to_le_bytes());
        }
        data
    }
    #[test]
    fn a_narrow_band_does_not_copy_the_whole_selection_or_pad_sparse_rows() {
        let mut coverage = Coverage::new(9216, 16, (0, 0, 9216, 128));
        for x in (0..9216).step_by(BLOCK) {
            *coverage.at(x, 15) = 1.;
        }
        let Coverage::Sparse { blocks, .. } = coverage else {
            panic!("a full-width band became dense");
        };
        assert_eq!(
            blocks.iter().flatten().map(|v| v.len()).sum::<usize>(),
            9216 * 16
        );

        let mut brush = test_brush();
        brush.wet = 0.;
        let mut surface = Surface::empty(1024, 1024, 64);
        let mut data = example();
        // A path spanning the canvas. A single band alone would qualify
        // for a contiguous 1 MiB snapshot, multiplied by every worker.
        for p in data[16 + POINT_BYTES..].chunks_exact_mut(POINT_BYTES) {
            p[..4].copy_from_slice(&1023f32.to_le_bytes());
            p[4..8].copy_from_slice(&1023f32.to_le_bytes());
        }
        let mask = vec![95; surface.w * surface.h];
        let job = OrderedPath {
            batch: Batch {
                selection: Some(&mask),
                ..batch(&brush)
            },
            path: Path::read(&mut data.as_slice(), &surface, &brush).unwrap(),
            secondary: None,
        };
        surface.clip.3 = surface.side;
        let mut scratch = StrokeScratch::default();
        assert!(job.paint(&mut surface, &mut scratch, false) > 0);
        assert!(surface.allocated() > 0);
        assert!(scratch.selected.is_empty());
    }

    #[test]
    fn bands_preserve_sparse_layout_and_bound_repeated_walks() {
        let whole = (0, 0, 4096, 4096);
        let mut coverage = Coverage::new(4096, 256, whole);
        *coverage.at(4095, 255) = 1.;
        let Coverage::Sparse { blocks, .. } = coverage else {
            panic!("a thin slice of a long diagonal became dense");
        };
        assert_eq!(blocks.iter().flatten().count(), 1);

        let mut brush = test_brush();
        brush.tips = 1;
        brush.wet = 0.;
        let surface = Surface::empty(4096, 4096, 64);
        let data = example();
        let mut job = OrderedPath {
            batch: batch(&brush),
            path: Path::read(&mut data.as_slice(), &surface, &brush).unwrap(),
            secondary: None,
        };
        job.path.length = 4096. * 2f32.sqrt();
        assert!(job.can_repeat());
        let mut multi = brush.clone();
        multi.tips = 4;
        job.batch = batch(&multi);
        assert!(!job.can_repeat());
        job.batch = batch(&brush);
        job.path.length = 22_000.;
        assert!(!job.can_repeat());
    }

    #[test]
    fn only_bounded_dry_washes_split_with_an_ordered_recorder() {
        rayon::ThreadPoolBuilder::new()
            .num_threads(4)
            .build()
            .unwrap()
            .install(|| {
                let mut brush = test_brush();
                brush.wet = 0.;
                brush.pooling = 0.45;
                brush.pressure_size = 0.;
                brush.aspect = 1.;
                let mut data = example();
                data[4..8].copy_from_slice(&176f32.to_le_bytes());
                let mut s = Surface::empty(311, 267, 32);
                let mut single = s.clone();
                let mut scratch = StrokeScratch::default();
                let path = Path::read(&mut data.as_slice(), &s, &brush).unwrap();
                let mut job = OrderedPath {
                    batch: batch(&brush),
                    path,
                    secondary: None,
                };
                let count = job.record_rows(&mut s, &mut scratch).expect("split wash");
                let footprint = scratch.painted;
                assert_eq!(job.paint(&mut single, &mut scratch, true), count);
                assert_eq!(scratch.painted, footprint);
                assert!(count > 1);
                for y in 0..s.h {
                    for x in 0..s.w {
                        assert_eq!(s.pixel(x, y), single.pixel(x, y));
                    }
                }
                let mut wet = brush.clone();
                wet.wet = 0.5;
                wet.pickup = 0.;
                job.batch = batch(&wet);
                assert_eq!(job.record_rows(&mut s, &mut scratch), None);
                job.batch = batch(&brush);
                let original = job.path.data;
                let mut lifted = original.to_vec();
                for point in lifted.chunks_exact_mut(POINT_BYTES) {
                    point[8..12].copy_from_slice(&0f32.to_le_bytes());
                }
                job.path.data = &lifted;
                let mut blank = Surface::empty(s.w, s.h, s.side);
                assert_eq!(job.record_rows(&mut blank, &mut scratch), Some(count));
                assert_eq!(blank.allocated(), 0);
                assert!(scratch.painted.0 >= scratch.painted.2);
                // Repeating the last point keeps distance, times and imprint
                // count unchanged. Only the control point limit is crossed.
                let mut repeated = original.to_vec();
                repeated.extend(original[2 * POINT_BYTES..].repeat(1025 - 3));
                job.path.data = &repeated[..1024 * POINT_BYTES];
                assert!(job.can_repeat());
                assert_eq!(job.record_rows(&mut s, &mut scratch), Some(count));
                job.path.data = &repeated;
                assert!(!job.can_repeat());
                assert_eq!(job.record_rows(&mut s, &mut scratch), None);
                job.path.data = original;
                let mut large = Surface::empty(4096, 2048, 64);
                job.path.area = large.clip;
                assert_eq!(job.record_rows(&mut large, &mut scratch), None);
            });
    }

    #[test]
    fn invalid_packet_keeps_the_preceding_batch() {
        let mut brush = test_brush();
        brush.wet = 0.;
        let good = batch(&brush);
        let bad = Batch {
            texture: b"x",
            ..good
        };
        let data = example().repeat(16);
        let packets: [Packet<'_>; 2] = [(good, &data), (bad, &data)];
        let mut reference = Surface::empty(192, 144, 32);
        Batch::series(&mut reference, &packets[..1], false).unwrap();
        for record in [false, true] {
            let mut result = Surface::empty(192, 144, 32);
            let mut steps = 0;
            let error = if record {
                Batch::schedule(&mut result, &packets, true, 0, Some(&mut |_, _| steps += 1))
            } else {
                Batch::dry(&mut result, &packets)
            };
            assert_eq!(error.unwrap_err(), "invalid texture dimensions");
            assert_eq!(steps, if record { 16 } else { 0 });
            for y in 0..result.h {
                for x in 0..result.w {
                    assert_eq!(result.pixel(x, y), reference.pixel(x, y));
                }
            }
        }
    }

    #[test]
    fn recording_tracks_stamp_support_and_keeps_empty_steps() {
        let brush = test_brush();
        let mut data = example();
        let mut distant = example();
        for point in distant[16..].chunks_exact_mut(POINT_BYTES) {
            for coord in point[..8].chunks_exact_mut(4) {
                let value = f32::from_le_bytes(coord.try_into().unwrap());
                coord.copy_from_slice(&(value + 256.).to_le_bytes());
            }
        }
        let mut lifted = distant.clone();
        for point in lifted[16..].chunks_exact_mut(POINT_BYTES) {
            point[8..12].copy_from_slice(&0f32.to_le_bytes());
        }
        let mut transparent = example();
        transparent[11] = 0;
        let mut outside = example();
        for point in outside[16..].chunks_exact_mut(POINT_BYTES) {
            point[0..4].copy_from_slice(&(-400f32).to_le_bytes());
        }
        // Two non-overlapping paths followed by two empty ones on the
        // same tiles. A parallel recorder has to reset both of its slots.
        data.extend(distant);
        data.extend(transparent);
        data.extend(lifted);
        data.extend(outside);
        let data = data.repeat(3);
        for parallel in [false, true] {
            let mut surface = Surface::empty(448, 448, 32);
            let path = Path::read(&mut data.as_slice(), &surface, &brush).unwrap();
            let mut seen = vec![];
            Batch::schedule(
                &mut surface,
                &[(batch(&brush), &data)],
                parallel,
                4,
                Some(&mut |_, bounds| seen.push(bounds)),
            )
            .unwrap();
            assert_eq!(seen.len(), 15);
            let (l, t, r, b) = seen[0];
            assert!(l < r && t < b);
            assert!(r < path.area.2 || b < path.area.3);
            assert!(seen[1].0 > r && seen[1].1 > b);
            for steps in seen.chunks_exact(5) {
                assert_eq!(steps[..2], seen[..2]);
                assert!(steps[2..].iter().all(|&(x, y, r, b)| x >= r || y >= b));
            }
            for y in 0..surface.h {
                for x in 0..surface.w {
                    if surface.pixel(x, y)[3] != 0. {
                        assert!(seen[..2]
                            .iter()
                            .any(|&(l, t, r, b)| { (l..r).contains(&x) && (t..b).contains(&y) }));
                    }
                }
            }
        }
    }
    #[test]
    fn cached_knots_keep_original_fiber_interpolation() {
        for count in [1., 1.27, 13., 31.49, 511.999, 512.] {
            let seed = 0xffff_ffee;
            let fibers = Fibers::new(seed, count);
            for step in -1024..=1024 {
                let at = (step as f32 / 512. + 1.) * 0.5 * count;
                for (channel, coord) in [(0, at), (0, at - 0.28), (0, at + 0.28), (1, at * 0.31)] {
                    let seed = if channel == 0 { seed } else { seed ^ 0xfade };
                    let i = coord.floor();
                    let f = coord - i;
                    let phase = (i as i32 as u32).wrapping_mul(7919);
                    let a = random(seed ^ phase);
                    let b = random(seed ^ phase.wrapping_add(7919));
                    let expected = a + (b - a) * (f * f * (3. - 2. * f));
                    assert_eq!(fibers.load(coord, channel).to_bits(), expected.to_bits());
                }
            }
        }
    }

    #[test]
    fn source_over_kernels_match_general_deposit() {
        for shape in [
            Shape::Round,
            Shape::Flat,
            Shape::Bristle,
            Shape::Fiber,
            Shape::Tip,
        ] {
            let mut brush = test_brush();
            brush.shape = shape;
            brush.pooling = 0.45;
            if brush.shape == Shape::Fiber {
                brush.relief = 0.85;
            }
            if brush.shape == Shape::Tip {
                brush.tip_width = 2;
                brush.tip_height = 2;
            }
            let record = example();
            let mut base = Surface::empty(123, 108, 32);
            base.gradient(
                (0., 0.),
                (123., 108.),
                [1., 0., 0., 1.],
                [0., 0., 1., 1.],
                false,
                false,
            );
            let path = Path::read(&mut record.as_slice(), &base, &brush).unwrap();
            let draw = |optimized: bool| {
                let mut layer = base.clone();
                let mut stroke = Stroke {
                    brush: &brush,
                    tip: &[31, 250, 112, 15],
                    texture: &[],
                    secondary: None,
                    lock: false,
                    rgb: path.rgb,
                    opacity: path.opacity,
                    seed: path.seed,
                    length: path.length,
                    carried: CLEAR,
                    fibers: (brush.shape == Shape::Fiber).then(|| Fibers::new(path.seed, 13.4)),
                    coverage: Coverage::new(layer.w, layer.h, (0, 0, layer.w, layer.h)),
                    origin: (0, 0),
                };
                path.imprints(&brush, |tip| {
                    if optimized && brush.shape == Shape::Fiber {
                        stroke.deposit::<true, true>(&mut layer, tip, path.rgb);
                    } else if optimized {
                        stroke.deposit::<true, false>(&mut layer, tip, path.rgb);
                    } else {
                        stroke.deposit::<false, false>(&mut layer, tip, path.rgb);
                    }
                });
                stroke.settle(&mut layer);
                let mut out = vec![0; layer.w * layer.h * 16];
                layer.pixels_into(layer.clip, true, false, &mut out);
                out
            };
            assert!(draw(true) == draw(false));
        }
    }

    #[test]
    fn wet_crosses_tiles() {
        let draw = |side| {
            let mut s = Surface::empty(128, 128, side);
            s.gradient(
                (0., 0.),
                (128., 128.),
                [1., 0., 0., 1.],
                [0., 0., 1., 1.],
                false,
                false,
            );
            assert!(batch(&test_brush()).run(&mut s, &example(), true).unwrap() > 50);
            let mut out = vec![0; 128 * 128 * 16];
            s.pixels_into(s.clip, true, false, &mut out);
            out
        };
        assert_eq!(draw(16), draw(128));
    }
    #[test]
    fn rejects_truncated_record() {
        let mut s = Surface::empty(8, 8, 16);
        assert!(batch(&test_brush())
            .run(&mut s, &example()[..24], true)
            .is_err());
    }
}
