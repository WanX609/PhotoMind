//! Pixels stay premultiplied and linear until the display/NumPy boundary.
use std::sync::OnceLock;

pub type Pixel = [f32; 4];
pub const CLEAR: Pixel = [0.; 4];

// Only this bit pattern can be dropped and reconstructed losslessly.
#[inline]
pub fn is_clear(pixel: &Pixel) -> bool {
    pixel.map(f32::to_bits) == [0; 4]
}

fn linear(c: f32) -> f32 {
    if c <= 0.04045 {
        c / 12.92
    } else {
        ((c + 0.055) / 1.055).powf(2.4)
    }
}

pub fn decode(byte: u8) -> f32 {
    static LUT: OnceLock<[f32; 256]> = OnceLock::new();
    LUT.get_or_init(|| std::array::from_fn(|i| linear(i as f32 / 255.)))[byte as usize]
}

fn srgb(c: f32) -> f32 {
    if c <= 0.0031308 {
        c * 12.92
    } else if c >= 1.0 {
        // The f32 power expression gives 0.99999994 for white. At exactly
        // half opacity that changes an encoded 128 to 127.
        1.0
    } else {
        1.055 * c.powf(1. / 2.4) - 0.055
    }
}

fn encode_exact(c: f32) -> u8 {
    (srgb(c) * 255. + 0.5) as u8
}

// Each bin covers 2^13 consecutive floats. Only reuse a byte if both ends
// round to it. Bins spanning an sRGB rounding boundary take the exact path.
// The eight exponents between 1/256 and 1 use 8 KiB. Their bytes are nonzero.
const MIN_BITS: u32 = 119 << 23;
const SHIFT: u32 = 13;
const BINS: usize = (8 << 23) >> SHIFT;

#[inline]
fn encode(c: f32) -> u8 {
    if c >= 1.0 {
        return 255;
    }
    let index = (c.to_bits().wrapping_sub(MIN_BITS) >> SHIFT) as usize;
    if index >= BINS {
        return encode_exact(c);
    }
    static TABLE: OnceLock<[u8; BINS]> = OnceLock::new();
    let byte = TABLE.get_or_init(|| {
        std::array::from_fn(|i| {
            let lo = MIN_BITS + ((i as u32) << SHIFT);
            let hi = lo + (1 << SHIFT) - 1;
            let a = encode_exact(f32::from_bits(lo));
            let b = encode_exact(f32::from_bits(hi));
            if a == b {
                a
            } else {
                0
            }
        })
    })[index];
    if byte == 0 {
        encode_exact(c)
    } else {
        byte
    }
}

pub fn unpack(bytes: &[u8]) -> Pixel {
    let a = bytes[3] as f32 / 255.;
    [
        decode(bytes[0]) * a,
        decode(bytes[1]) * a,
        decode(bytes[2]) * a,
        a,
    ]
}

/// Interchange rasters use either straight sRGB8 or straight linear RGBA16LE.
#[inline]
pub fn unpack_raster(bytes: &[u8], stride: usize) -> Pixel {
    if stride == 4 {
        return unpack(bytes);
    }
    let read = |i: usize| u16::from_le_bytes([bytes[i], bytes[i + 1]]) as f32 / 65535.;
    let a = read(6);
    [read(0) * a, read(2) * a, read(4) * a, a]
}

#[inline]
pub fn rgba(p: Pixel) -> [u8; 4] {
    if p[3] == 1.0 {
        return [encode(p[0]), encode(p[1]), encode(p[2]), 255];
    }
    let a = (p[3] * 255. + 0.5) as u8;
    if a == 0 {
        return [0; 4];
    }
    [
        encode(p[0] / p[3]),
        encode(p[1] / p[3]),
        encode(p[2] / p[3]),
        a,
    ]
}

#[inline]
pub fn scale(p: Pixel, a: f32) -> Pixel {
    [p[0] * a, p[1] * a, p[2] * a, p[3] * a]
}

#[inline]
pub fn lerp(a: Pixel, b: Pixel, t: f32) -> Pixel {
    std::array::from_fn(|i| a[i] + (b[i] - a[i]) * t)
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, serde::Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Mode {
    Normal,
    Multiply,
    Screen,
    Overlay,
    Darken,
    Lighten,
    Add,
    Difference,
    SoftLight,
    HardLight,
    ColorDodge,
    ColorBurn,
    LinearBurn,
    Exclusion,
    Subtract,
    Divide,
    Hue,
    Saturation,
    Color,
    Luminosity,
    Erase,
}
impl Mode {
    #[inline]
    fn channel(self, b: f32, s: f32) -> f32 {
        match self {
            Self::Multiply => b * s,
            Self::Screen => b + s - b * s,
            Self::Overlay => {
                if b < 0.5 {
                    2. * b * s
                } else {
                    1. - 2. * (1. - b) * (1. - s)
                }
            }
            Self::Darken => b.min(s),
            Self::Lighten => b.max(s),
            Self::Add => (b + s).min(1.),
            Self::Difference => (b - s).abs(),
            Self::HardLight => {
                if s < 0.5 {
                    2. * s * b
                } else {
                    1. - 2. * (1. - s) * (1. - b)
                }
            }
            Self::ColorDodge if b == 0. => 0.,
            Self::ColorDodge => (b / (1. - s)).min(1.),
            Self::ColorBurn if b == 1. => 1.,
            Self::ColorBurn => 1. - ((1. - b) / s).min(1.),
            Self::LinearBurn => (b + s - 1.).max(0.),
            Self::Exclusion => b + s - 2. * b * s,
            Self::Subtract => (b - s).max(0.),
            Self::Divide if s == 0. => 1.,
            Self::Divide => (b / s).min(1.),
            Self::SoftLight if s <= 0.5 => b - (1. - 2. * s) * b * (1. - b),
            Self::SoftLight => {
                let d = if b <= 0.25 {
                    ((16. * b - 12.) * b + 4.) * b
                } else {
                    b.sqrt()
                };
                b + (2. * s - 1.) * (d - b)
            }
            _ => s,
        }
    }
}

// W3C Compositing and Blending Level 1 §10. Non-separable modes use
// unassociated colour in the document's blend space. Scale the channel
// range around its luminance so clipping never shifts that luminance.
fn nonseparable(mode: Mode, b: Pixel, s: Pixel) -> [f32; 3] {
    let components =
        |c: Pixel| -> [f32; 3] { std::array::from_fn(|i| (c[i] / c[3]).clamp(0., 1.)) };
    let lum = |c: [f32; 3]| 0.30 * c[0] + 0.59 * c[1] + 0.11 * c[2];
    let span = |c: [f32; 3]| c[0].max(c[1]).max(c[2]) - c[0].min(c[1]).min(c[2]);
    let (back, source) = (components(b), components(s));
    let (hue, saturation, light) = match mode {
        Mode::Hue => (source, span(back), lum(back)),
        Mode::Saturation => (back, span(source), lum(back)),
        Mode::Color => (source, span(source), lum(back)),
        _ => (back, span(back), lum(source)),
    };
    let range = span(hue);
    if range <= f32::EPSILON {
        return [light; 3];
    }
    let center = lum(hue);
    let mut k = saturation / range;
    for c in hue {
        if c < center {
            k = k.min(light / (center - c));
        }
        if c > center {
            k = k.min((1. - light) / (c - center));
        }
    }
    hue.map(|c| (light + k * (c - center)).clamp(0., 1.))
}

/// Source-atop for locked paint layers, source-over otherwise.
#[inline]
pub fn blend(b: Pixel, s: Pixel, mode: Mode, lock: bool) -> Pixel {
    if s[3] <= 0. {
        return b;
    }
    if mode == Mode::Erase {
        return if lock { b } else { scale(b, 1. - s[3]) };
    }
    if b[3] <= 0. {
        return if lock { CLEAR } else { s };
    }
    let mut out = scale(b, 1. - s[3]);
    if mode == Mode::Normal {
        // Ordinary source-over uses identical arithmetic for all four channels.
        if !lock {
            return std::array::from_fn(|i| out[i] + s[i]);
        }
        for i in 0..3 {
            out[i] += s[i] * b[3];
        }
    } else if matches!(
        mode,
        Mode::Hue | Mode::Saturation | Mode::Color | Mode::Luminosity
    ) {
        let mixed = nonseparable(mode, b, s);
        for i in 0..3 {
            out[i] += mixed[i] * s[3] * b[3] + if lock { 0. } else { s[i] * (1. - b[3]) };
        }
    } else {
        for i in 0..3 {
            let col = mode.channel((b[i] / b[3]).clamp(0., 1.), (s[i] / s[3]).clamp(0., 1.));
            out[i] += col * s[3] * b[3] + if lock { 0. } else { s[i] * (1. - b[3]) };
        }
    }
    out[3] = if lock { b[3] } else { out[3] + s[3] };
    out
}

#[inline]
fn convert(mut p: Pixel, transfer: fn(f32) -> f32) -> Pixel {
    let a = p[3];
    if a <= 0. {
        return CLEAR;
    }
    for c in &mut p[..3] {
        *c = transfer((*c / a).clamp(0., 1.)) * a;
    }
    p
}

#[inline]
pub fn lerp_srgb(a: Pixel, b: Pixel, t: f32) -> Pixel {
    // A pass-through group can detach a whole tile to change one pixel.
    // Unchanged neighbours must not make a lossy transfer round trip.
    if t == 0. || a == b {
        return a;
    }
    convert(lerp(convert(a, srgb), convert(b, srgb), t), linear)
}

// Only the layer boundary is encoded. Wet pigment, pixel storage, masks and
// all native projects keep their existing linear-light interpretation.
#[inline]
pub fn blend_srgb(b: Pixel, s: Pixel, mode: Mode, lock: bool) -> Pixel {
    if b[3] <= 0.
        || s[3] <= 0.
        || mode == Mode::Erase
        || (s[3] == 1. && mode == Mode::Normal && !lock)
    {
        return blend(b, s, mode, lock);
    }
    convert(
        blend(convert(b, srgb), convert(s, srgb), mode, lock),
        linear,
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn only_positive_zero_is_interchangeable_with_unallocated_storage() {
        assert!(is_clear(&CLEAR));
        assert!(!is_clear(&[-0., 0., 0., 0.]));
        assert!(!is_clear(&[0., f32::from_bits(1), 0., 0.]));
    }

    #[test]
    fn transfer_boundaries() {
        for i in 0..=BINS as u32 {
            let start = MIN_BITS + (i << SHIFT);
            for bits in [start - 1, start, start + 1, start + 4096] {
                let c = f32::from_bits(bits);
                assert_eq!(encode(c), encode_exact(c));
            }
        }
        for c in [-1., 0., 0.0031308, 0.0036, 1.01, f32::NAN] {
            assert_eq!(encode(c), encode_exact(c));
        }
    }
    #[test]
    #[ignore = "exhaustive transfer check, run with cargo test --release -- --ignored"]
    fn every_cached_f32_matches_exact_transfer() {
        for bits in MIN_BITS..1f32.to_bits() {
            let c = f32::from_bits(bits);
            assert_eq!(encode(c), encode_exact(c), "input bits: {bits}");
        }
    }
    #[test]
    fn round_trip() {
        for i in 0..=255 {
            let src = [i, 255 - i, i, 47];
            assert_eq!(rgba(unpack(&src)), src);
        }
    }
    #[test]
    fn encoded_composition_and_interchange_precision() {
        let b = [0., 0., 0., 1.];
        let s = [0.5, 0., 0., 0.5];
        assert_eq!(
            rgba(blend_srgb(b, s, Mode::Normal, false)),
            [128, 0, 0, 255]
        );
        assert_eq!(rgba(blend(b, s, Mode::Normal, false)), [188, 0, 0, 255]);
        assert_eq!(
            unpack_raster(&[1, 0, 2, 0, 3, 0, 255, 255], 8),
            [1. / 65535., 2. / 65535., 3. / 65535., 1.]
        );
    }
    #[test]
    fn opacity_and_alpha_lock() {
        let b = [0.4, 0., 0., 0.4];
        let s = [0., 0.5, 0., 0.5];
        assert_eq!(blend(b, s, Mode::Normal, true), [0.2, 0.2, 0., 0.4]);
        assert_eq!(blend(b, s, Mode::Normal, false), [0.2, 0.5, 0., 0.7]);
        assert_eq!(blend(b, s, Mode::Erase, false), [0.2, 0., 0., 0.2]);
    }
}
