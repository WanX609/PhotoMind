//! Pixels stay premultiplied and linear until the display/NumPy boundary.
use std::sync::OnceLock;

pub type Pixel = [f32; 4];
pub const CLEAR: Pixel = [0.; 4];

pub fn decode(byte: u8) -> f32 {
    static LUT: OnceLock<[f32; 256]> = OnceLock::new();
    LUT.get_or_init(|| {
        std::array::from_fn(|i| {
            let c = i as f32 / 255.;
            if c <= 0.04045 {
                c / 12.92
            } else {
                ((c + 0.055) / 1.055).powf(2.4)
            }
        })
    })[byte as usize]
}

fn encode_exact(c: f32) -> u8 {
    let value = if c <= 0.0031308 {
        c * 12.92
    } else {
        1.055 * c.powf(1. / 2.4) - 0.055
    };
    (value * 255. + 0.5) as u8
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

#[inline]
pub fn rgba(p: Pixel) -> [u8; 4] {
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
    } else {
        for i in 0..3 {
            let col = mode.channel((b[i] / b[3]).clamp(0., 1.), (s[i] / s[3]).clamp(0., 1.));
            out[i] += col * s[3] * b[3] + if lock { 0. } else { s[i] * (1. - b[3]) };
        }
    }
    out[3] = if lock { b[3] } else { out[3] + s[3] };
    out
}

#[cfg(test)]
mod tests {
    use super::*;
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
    fn opacity_and_alpha_lock() {
        let b = [0.4, 0., 0., 0.4];
        let s = [0., 0.5, 0., 0.5];
        assert_eq!(blend(b, s, Mode::Normal, true), [0.2, 0.2, 0., 0.4]);
        assert_eq!(blend(b, s, Mode::Normal, false), [0.2, 0.5, 0., 0.7]);
        assert_eq!(blend(b, s, Mode::Erase, false), [0.2, 0., 0., 0.2]);
    }
}
