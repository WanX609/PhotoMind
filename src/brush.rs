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

// Both the wet imprint and pigment left when it settles obey the same cap.
#[inline]
fn acceptance(b: &Brush, texture: &[u8], x: usize, y: usize) -> f32 {
    if !texture.is_empty() {
        let i = (y % b.texture_height) * b.texture_width + x % b.texture_width;
        1. - b.grain * (1. - texture[i] as f32 / 255.)
    } else if b.shape == Shape::Fiber && b.grain > 0. {
        let paper = paper_noise(x, y);
        1. - b.grain * paper * paper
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

// A long diagonal can touch a small fraction of its bounding rectangle. Allocate
// only visited blocks in that case, while keeping small strokes contiguous.
const BLOCK: usize = 64;
enum Coverage {
    Dense {
        data: Vec<f32>,
        stride: usize,
    },
    Sparse {
        blocks: Vec<Option<Box<[f32]>>>,
        cols: usize,
    },
}
impl Coverage {
    fn new(width: usize, height: usize) -> Self {
        if width * height <= 1_048_576 {
            Self::Dense {
                data: vec![0.; width * height],
                stride: width,
            }
        } else {
            let cols = width.div_ceil(BLOCK);
            Self::Sparse {
                blocks: vec![None; cols * height.div_ceil(BLOCK)],
                cols,
            }
        }
    }

    #[inline]
    fn at(&mut self, x: usize, y: usize) -> &mut f32 {
        match self {
            Self::Dense { data, stride } => &mut data[y * *stride + x],
            Self::Sparse { blocks, cols } => {
                let slot = &mut blocks[(y / BLOCK) * *cols + x / BLOCK];
                let buf = slot.get_or_insert_with(|| vec![0.; BLOCK * BLOCK].into_boxed_slice());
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
            Coverage::Sparse { blocks, cols } => {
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
        let Imprint {
            bounds,
            cos,
            sin,
            half_y,
            r,
            id,
            flow,
            travel,
            ..
        } = tip;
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
            let f = 1. + (random(id.wrapping_add(4)) - 0.5) * b.variation;
            for c in &mut pigment[0..3] {
                *c = (*c * f).min(1.);
            }
        }
        let pixel_edge = (0.5 / half_y).min(1.);
        let fibers = self.fibers.as_ref();
        let resolved = fibers.map_or(0., |f| (2. * half_y / f.count).min(1.));
        let grain = b.grain;
        let coverage = &mut self.coverage;
        let alpha = if b.pooling > 0. && b.wet != 1. {
            self.opacity * (1. - 0.5 * b.pooling)
        } else {
            self.opacity
        };
        s.imprint(bounds, |x, y, row| {
            for (j, pix) in row.iter_mut().enumerate() {
                let (u, v, d) = tip.distance(x + j, y, &b.shape);
                if d > 1. + pixel_edge {
                    continue;
                }
                // Modulate the fringe inside the recorded footprint, so the
                // bounds used by replay and partial redraw remain conservative.
                let d = if b.wicking > 0. && d > 0.46 {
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
                if b.shape == Shape::Tip {
                    if d >= 1. {
                        continue;
                    }
                    let tx = (((u + 1.) * 0.5 * b.tip_width as f32) as usize).min(b.tip_width - 1);
                    let ty =
                        (((v + 1.) * 0.5 * b.tip_height as f32) as usize).min(b.tip_height - 1);
                    strength *= self.tip[ty * b.tip_width + tx] as f32 / 255.;
                }
                if b.shape == Shape::Bristle {
                    let strand = ((v + 1.) * 0.5 * b.bristles as f32) as i32 as u32;
                    let load = random(self.seed ^ strand.wrapping_mul(7919));
                    strength *= (load * 1.6 - 0.28).clamp(0., 1.);
                } else if let Some(profile) = fibers {
                    let at = (v + 1.) * 0.5 * profile.count;
                    let fine = profile.load(at, 0);
                    let coarse = profile.load(at * 0.31, 1);
                    let load = (1.56 * fine + 0.48 * coarse - 0.46).clamp(0.04, 1.);
                    strength *= 0.56 + resolved * (load - 0.56);
                    if b.relief > 0. && b.wet < 1. {
                        // A slope across a continuous bundle catches light from
                        // upper left. Project it onto the brush normal, keeping
                        // highlights fixed to canvas space on a turning stroke.
                        let slope = profile.load(at + 0.28, 0) - profile.load(at - 0.28, 0);
                        let light = 0.82 * cos - 0.57 * sin;
                        let amount = b.relief
                            * resolved
                            * (half_y / 6.).min(1.)
                            * (1. - b.depletion * travel / self.length.max(1.));
                        ridge = (2.5 * slope * light).clamp(-1., 1.) * amount;
                    }
                }
                let mut alpha = alpha;
                if !self.texture.is_empty() || b.shape == Shape::Fiber {
                    alpha *= acceptance(b, self.texture, x + j, y);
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
                let mut paint = if let Some(other) = self.secondary {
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
                *pix = blend(*pix, scale(paint, a), b.mode, self.lock);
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
    // Replay and backwards dependency analysis must agree on spacing, pressure,
    // scatter, multiple tips, and the exact same floating-point sample locations.
    fn imprints(&self, b: &Brush, mut emit: impl FnMut(Imprint)) -> usize {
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
            let step = (diam * spacing).max(0.35);
            count += 1;
            if diam < 0.01 || pressure <= 0. || self.opacity == 0. {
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
        let pad = (1. + b.scatter) * size + 4.;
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

struct OrderedPath<'a> {
    batch: Batch<'a>,
    path: Path<'a>,
    secondary: Option<Pixel>,
}

impl OrderedPath<'_> {
    fn paint(&self, s: &mut Surface, scratch: &mut Vec<Pixel>) -> usize {
        self.batch.paint(s, &self.path, self.secondary, scratch)
    }
}

impl Batch<'_> {
    fn paint(
        &self,
        s: &mut Surface,
        path: &Path<'_>,
        secondary: Option<Pixel>,
        scratch: &mut Vec<Pixel>,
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
            return 0;
        }
        // A feathered mask is applied after EACH stroke, including wet pickup.
        // For small marks reuse a contiguous row-major buffer. Bound its
        // size for long diagonals by falling back to the sparse copy-on-write path.
        let area = (x0, y0, x1, y1);
        let mut before = None;
        if selection.is_some() {
            if (x1 - x0) * (y1 - y0) > 65536 {
                before = Some(s.clone());
            } else {
                s.capture(area, scratch);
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
                Coverage::new(x1 - x0, y1 - y0)
            } else {
                Coverage::new(0, 0)
            },
            origin: (x0, y0),
        };
        let dabs = path.imprints(b, |tip| stroke.stamp(s, tip));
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
                            *pix = lerp(scratch[offset + j], *pix, weights[j] as f32 / 255.);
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

    // A wet stroke must see the final colour of every previous stroke it
    // can touch. Only dispatch consecutive paths with entirely disjoint
    // tile footprints, including the pickup neighbourhood and any display
    // sampling margin. Each worker temporarily owns whole tiles, no copies.
    pub(crate) fn ordered(
        s: &mut Surface,
        packets: &[Packet<'_>],
        parallel: bool,
        margin: usize,
        mut observe: impl FnMut(&Surface, Rect),
    ) -> Result<usize, String> {
        let mut scratch = Vec::new();
        let mut dabs = 0;
        if !parallel
            || packets.iter().map(|p| p.1.len()).sum::<usize>() < 1024
            || !s.can_split_rows()
            || s.clip != (0, 0, s.w, s.h)
            || s.tiles.len() > 8192
            || packets.iter().any(|p| p.0.selection.is_some())
        {
            for &(batch, mut buf) in packets {
                let secondary = batch.setup(s)?;
                while !buf.is_empty() {
                    let path = Path::read(&mut buf, s, batch.brush)?;
                    dabs += batch.paint(s, &path, secondary, &mut scratch);
                    observe(s, path.area);
                }
            }
            return Ok(dabs);
        }

        use rayon::prelude::*;

        let (side, cols, w, h) = (s.side, s.cols, s.w, s.h);
        let limit = (rayon::current_num_threads() * 2).min(16);
        let mut local = Vec::new();
        let mut paths: Vec<OrderedPath<'_>> = Vec::with_capacity(limit);
        let mut busy = vec![0_usize; s.tiles.len()];
        let mut group = 1;
        let tile_rows = |(l, t, r, b): Rect| {
            let (x, y) = (
                l.saturating_sub(margin) / side,
                t.saturating_sub(margin) / side,
            );
            let end = (r + margin).min(w).div_ceil(side);
            (y..(b + margin).min(h).div_ceil(side)).map(move |j| j * cols + x..j * cols + end)
        };
        let flush = |s: &mut Surface,
                     paths: &[OrderedPath<'_>],
                     local: &mut Vec<(Surface, Vec<Pixel>)>,
                     scratch: &mut Vec<Pixel>,
                     observe: &mut dyn FnMut(&Surface, Rect)| {
            let count: usize;
            if paths.len() < 2 {
                count = paths.iter().map(|job| job.paint(s, scratch)).sum();
            } else {
                while local.len() < paths.len() {
                    local.push((Surface::empty(s.w, s.h, side), Vec::new()));
                }
                let slots = &mut local[..paths.len()];
                let exchange = |s: &mut Surface, slots: &mut [(Surface, Vec<Pixel>)]| {
                    for (job, (layer, _)) in paths.iter().zip(slots) {
                        for row in tile_rows(job.path.area) {
                            s.tiles[row.clone()].swap_with_slice(&mut layer.tiles[row]);
                        }
                    }
                };
                exchange(s, slots);
                count = slots
                    .par_iter_mut()
                    .zip(paths)
                    .map(|((layer, patch), job)| job.paint(layer, patch))
                    .sum();
                exchange(s, slots);
            }
            for job in paths {
                observe(s, job.path.area);
            }
            count
        };
        for &(batch, mut buf) in packets {
            let secondary = batch.setup(s)?;
            while !buf.is_empty() {
                let mut path = Path::read(&mut buf, s, batch.brush)?;
                if path.area.0 >= path.area.2 || path.area.1 >= path.area.3 {
                    path.area = (0, 0, 0, 0);
                }
                if paths.len() == limit
                    || tile_rows(path.area).any(|row| busy[row].contains(&group))
                {
                    dabs += flush(s, &paths, &mut local, &mut scratch, &mut observe);
                    paths.clear();
                    group += 1;
                }
                for row in tile_rows(path.area) {
                    busy[row].fill(group);
                }
                paths.push(OrderedPath {
                    batch,
                    path,
                    secondary,
                });
            }
        }
        dabs += flush(s, &paths, &mut local, &mut scratch, &mut observe);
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
        if packets.iter().any(|(b, _)| b.brush.wet > 0.) {
            return Self::ordered(s, packets, parallel, 0, |_, _| {});
        }
        let threshold = if packets.len() == 1 { 8192 } else { 1024 };
        if !parallel
            || packets.iter().map(|p| p.1.len()).sum::<usize>() < threshold
            || !s.can_split_rows()
        {
            return Self::ordered(s, packets, false, 0, |_, _| {});
        }
        let mut dabs = 0;
        let mut paths = Vec::new();
        // Keep preparation bounded independently of the total recording length.
        for &(batch, mut buf) in packets {
            let secondary = batch.setup(s)?;
            while !buf.is_empty() {
                let path = Path::read(&mut buf, s, batch.brush)?;
                if path.area.0 < path.area.2 && path.area.1 < path.area.3 && path.opacity != 0. {
                    paths.push(OrderedPath {
                        batch,
                        path,
                        secondary,
                    });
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
            let (x, y, r, b) = job.path.area;
            top = top.min(y);
            bottom = bottom.max(b);
            area = area.saturating_add((r - x) * (b - y));
        }
        let jobs = (area / (s.side * s.side)).min(2 * rayon::current_num_threads());
        if paths.len() < 16 || jobs < 2 || top / s.side == (bottom - 1) / s.side {
            let mut scratch = Vec::new();
            return paths.iter().map(|job| job.paint(s, &mut scratch)).sum();
        }
        s.parallel_rows(top, bottom, jobs, |band| {
            let mut scratch = Vec::new();
            let mut count = 0;
            for job in paths {
                let (_, top, _, bottom) = job.path.area;
                if top < band.clip.3 && bottom > band.clip.1 {
                    let n = job.paint(band, &mut scratch);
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
