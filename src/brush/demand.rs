//! Wet dependencies in both directions. An edit can travel forwards via
//! pickups. Repainting a crop must first find its source pixels backwards.
use super::{Brush, Imprint, Path};
use crate::surface::{Rect, Surface};
use pyo3::{exceptions::PyValueError, prelude::*};

#[pyclass(module = "impasto._native")]
pub(crate) struct WetWindow {
    bounds: Rect,
    stride: usize,
    bits: Vec<u64>,
    remaining: usize,
    brush: Option<Brush>,
    tips: Vec<Imprint>,
}

pub(crate) fn mask(word: usize, x: usize, r: usize) -> u64 {
    (u64::MAX << x.saturating_sub(word * 64)) & (u64::MAX >> ((word + 1) * 64).saturating_sub(r))
}

impl WetWindow {
    fn check(&self, s: &Surface) -> PyResult<()> {
        if s.w.div_ceil(64) != self.stride || s.h * self.stride != self.bits.len() {
            return Err(PyValueError::new_err("pickup bounds changed"));
        }
        Ok(())
    }

    fn mark<'a>(
        &self,
        s: &Surface,
        mut data: &'a [u8],
        brush: &Brush,
    ) -> PyResult<Option<Path<'a>>> {
        self.check(s)?;
        let path = Path::read(&mut data, s, brush).map_err(PyValueError::new_err)?;
        if !data.is_empty() {
            return Err(PyValueError::new_err("expected one mark"));
        }
        Ok((path.opacity != 0. && self.needed(path.area, |_, _| true)).then_some(path))
    }

    fn needed(&self, area: Rect, test: impl Fn(usize, usize) -> bool) -> bool {
        let (l, t, r, b) = self.bounds;
        let (x, y, u, v) = (l.max(area.0), t.max(area.1), r.min(area.2), b.min(area.3));
        if x >= u || y >= v {
            return false;
        }
        (y..v).any(|row| {
            (x / 64..u.div_ceil(64)).any(|i| {
                let mut bits = self.bits[row * self.stride + i] & mask(i, x, u);
                while bits != 0 {
                    if test(i * 64 + bits.trailing_zeros() as usize, row) {
                        return true;
                    }
                    bits &= bits - 1;
                }
                false
            })
        })
    }
}

// Keep the same bound on geometry work in either direction, including
// multi-tip brushes at the minimum step of Path::imprints.
fn long_path(path: &Path<'_>, brush: &Brush) -> bool {
    (path.length / 0.35 + 1.) * brush.tips as f32 > 16384.
}

#[pymethods]
impl WetWindow {
    #[new]
    fn new(s: &Surface, window: Rect) -> PyResult<Self> {
        if !crate::valid(s, window) || s.w * s.h > 16_777_216 {
            return Err(PyValueError::new_err("invalid pickup window"));
        }
        let (x, y, r, b) = window;
        let stride = s.w.div_ceil(64);
        let mut bits = vec![0; stride * s.h];
        for row in y..b {
            for i in x / 64..r.div_ceil(64) {
                bits[row * stride + i] = mask(i, x, r);
            }
        }
        Ok(Self {
            bounds: window,
            stride,
            bits,
            // Per-region budget for dabs, in-bounds pickups and candidate pixels.
            remaining: 1024 * 1024,
            brush: None,
            tips: Vec::new(),
        })
    }

    fn apply(&mut self, s: &mut Surface) -> PyResult<()> {
        self.check(s)?;
        s.pickups = Some(std::mem::take(&mut self.bits).into());
        Ok(())
    }

    fn set_brush(
        &mut self,
        settings: crate::BrushInput,
        tip: &[u8],
        texture: &[u8],
    ) -> PyResult<()> {
        let brush = settings.resolve().map_err(PyValueError::new_err)?;
        brush
            .validate(tip, texture)
            .map_err(PyValueError::new_err)?;
        self.brush = Some(brush);
        Ok(())
    }

    // From the first possible pickup, conservatively include the entire
    // remaining trail. None asks the caller to discard this mask and repaint.
    fn propagate(&mut self, s: &Surface, data: &[u8]) -> PyResult<Option<Rect>> {
        let brush = self
            .brush
            .as_ref()
            .ok_or_else(|| PyValueError::new_err("missing brush"))?;
        let Some(path) = self.mark(s, data, brush)? else {
            return Ok(Some(self.bounds));
        };
        if long_path(&path, brush) {
            return Ok(None);
        }
        let mut carrying = false;
        let mut bounds = self.bounds;
        path.imprints(brush, |tip| {
            self.remaining = self.remaining.saturating_sub(1);
            if self.remaining == 0 {
                return;
            }
            if !carrying {
                tip.samples(s.w, s.h, |x, y| {
                    self.remaining = self.remaining.saturating_sub(1);
                    carrying |= self.bits[y * self.stride + x / 64] & (1 << (x % 64)) != 0;
                });
                if !carrying {
                    return;
                }
            }
            let (x, y, u, v) = s.bounds(tip.bounds);
            if x >= u || y >= v {
                return;
            }
            self.remaining = self.remaining.saturating_sub((u - x) * (v - y));
            if self.remaining == 0 {
                return;
            }
            let edge = 1. + tip.pixel_edge();
            for row in y..v {
                for col in x..u {
                    if tip.distance(col, row, &brush.shape).2 <= edge {
                        self.bits[row * self.stride + col / 64] |= 1 << (col % 64);
                        bounds.0 = bounds.0.min(col);
                        bounds.1 = bounds.1.min(row);
                        bounds.2 = bounds.2.max(col + 1);
                        bounds.3 = bounds.3.max(row + 1);
                    }
                }
            }
        });
        self.bounds = bounds;
        Ok((self.remaining != 0).then_some(bounds))
    }

    fn trace(&mut self, s: &Surface, data: &[u8]) -> PyResult<Option<Rect>> {
        let brush = self
            .brush
            .as_ref()
            .ok_or_else(|| PyValueError::new_err("missing brush"))?;
        let Some(path) = self.mark(s, data, brush)? else {
            return Ok(None);
        };
        // Limit temporary geometry for very long, heavily scattered paths.
        // Marking the whole path as needed is always conservative.
        if long_path(&path, brush) {
            let (x, y, r, b) = path.area;
            for row in y..b {
                for i in x / 64..r.div_ceil(64) {
                    self.bits[row * self.stride + i] |= mask(i, x, r);
                }
            }
            let (l, t, u, v) = self.bounds;
            self.bounds = (l.min(x), t.min(y), u.max(r), v.max(b));
            return Ok(Some(self.bounds));
        }
        let mut tips = std::mem::take(&mut self.tips);
        tips.clear();
        let mut end = 0;
        path.imprints(brush, |tip| {
            tips.push(tip);
            let edge = 1. + tip.pixel_edge();
            if self.needed(tip.bounds, |x, y| {
                tip.distance(x, y, &brush.shape).2 <= edge
            }) {
                end = tips.len();
            }
        });
        // Only the prefix through the last contributing dab can affect
        // this window. Include every earlier pickup along its path.
        for tip in &tips[..end] {
            tip.samples(s.w, s.h, |x, y| {
                self.bits[y * self.stride + x / 64] |= 1 << (x % 64);
                let (l, t, r, b) = self.bounds;
                self.bounds = (l.min(x), t.min(y), r.max(x + 1), b.max(y + 1));
            });
        }
        self.tips = tips;
        Ok((end > 0).then_some(self.bounds))
    }
}
