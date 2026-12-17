mod brush;
mod color;
mod region;
mod surface;

use color::{rgba, unpack, Mode, CLEAR};
use pyo3::{exceptions::PyValueError, prelude::*, types::PyBytes};
use rayon::prelude::*;
use surface::{Rect, Surface};

fn check(ok: bool, reason: &str) -> PyResult<()> {
    if ok {
        Ok(())
    } else {
        Err(PyValueError::new_err(reason.to_owned()))
    }
}
fn valid(s: &Surface, r: Rect) -> bool {
    r.0 < r.2 && r.1 < r.3 && r.2 <= s.w && r.3 <= s.h
}
fn compatible(a: &Surface, b: &Surface) -> bool {
    (a.w, a.h, a.side) == (b.w, b.h, b.side)
}
fn coords(p: (f32, f32)) -> bool {
    p.0.abs() < 1e7 && p.1.abs() < 1e7
}

/// Scan packed operation bounds without materializing Python objects for non-hits.
#[pyfunction]
fn intersections(bounds: &[u8], area: (i32, i32, i32, i32)) -> PyResult<Vec<usize>> {
    let (records, tail) = bounds.as_chunks::<16>();
    check(tail.is_empty(), "invalid packed rectangles")?;
    let (x, y, right, bottom) = area;
    Ok(records
        .iter()
        .enumerate()
        .filter_map(|(i, rect)| {
            let edge = |k: usize| i32::from_le_bytes(rect[k..k + 4].try_into().unwrap());
            (edge(0) < right && edge(4) < bottom && edge(8) > x && edge(12) > y).then_some(i)
        })
        .collect())
}

#[pymethods]
impl Surface {
    #[new]
    fn new(width: usize, height: usize, tile: usize) -> PyResult<Self> {
        check(
            (16..=1024).contains(&tile) && tile.is_power_of_two(),
            "tile must be a power of two in [16,1024]",
        )?;
        check(
            (1..=32768).contains(&width)
                && (1..=32768).contains(&height)
                && width * height <= 134217728,
            "invalid canvas size",
        )?;
        Ok(Self::empty(width, height, tile))
    }
    fn fork(&self) -> Self {
        self.clone()
    }
    fn tile_count(&self) -> usize {
        self.allocated()
    }
    /// Conservative bounds of allocated tiles. Empty or erased tiles are harmless.
    fn tile_bounds(&self) -> Option<Rect> {
        let mut area = (self.w, self.h, 0, 0);
        for (i, tile) in self.tiles.iter().enumerate() {
            if tile.is_none() {
                continue;
            }
            let x = (i % self.cols) * self.side;
            let y = (i / self.cols) * self.side;
            area.0 = area.0.min(x);
            area.1 = area.1.min(y);
            area.2 = area.2.max((x + self.side).min(self.w));
            area.3 = area.3.max((y + self.side).min(self.h));
        }
        (area.2 != 0).then_some(area)
    }
    fn set_clip(&mut self, r: Rect) -> PyResult<()> {
        check(valid(self, r), "invalid clip")?;
        self.clip = r;
        Ok(())
    }
    fn clear(&mut self) {
        if self.clip == (0, 0, self.w, self.h) {
            self.tiles.fill(None);
        } else {
            self.visit(self.clip, |_, _, row| row.fill(CLEAR));
        }
    }
    fn sample(&self, x: usize, y: usize) -> PyResult<[u8; 4]> {
        check(x < self.w && y < self.h, "sample outside canvas")?;
        Ok(rgba(self.pixel(x, y)))
    }
    // An isolated one-pixel surface reuses the exact same grouping and blending path.
    fn one(&self, x: usize, y: usize) -> PyResult<Self> {
        check(x < self.w && y < self.h, "sample outside canvas")?;
        let mut out = Self::empty(1, 1, 1);
        out.tiles[0] = Some(std::sync::Arc::new(vec![self.pixel(x, y)]));
        Ok(out)
    }

    #[staticmethod]
    fn blank_pixel() -> Self {
        Self::empty(1, 1, 1)
    }
    fn sample_many<'py>(&self, py: Python<'py>, points: &[u8]) -> PyResult<Bound<'py, PyBytes>> {
        check(
            points.len().is_multiple_of(8),
            "expected int32 coordinate pairs",
        )?;
        let mut out = Vec::with_capacity(points.len() / 2);
        for pair in points.as_chunks::<8>().0 {
            let x = u32::from_le_bytes(pair[..4].try_into().unwrap()) as usize;
            let y = u32::from_le_bytes(pair[4..].try_into().unwrap()) as usize;
            out.extend(self.sample(x, y)?);
        }
        Ok(PyBytes::new(py, &out))
    }
    fn read<'py>(
        &self,
        py: Python<'py>,
        rect: Rect,
        linear: bool,
        parallel: bool,
    ) -> PyResult<Bound<'py, PyBytes>> {
        check(valid(self, rect), "invalid read bounds")?;
        let (x, y, r, b) = rect;
        let bytes = (r - x) * (b - y) * if linear { 16 } else { 4 };
        // The returned bytes back NumPy's read-only array directly. Avoid allocating
        // a second full-frame Rust Vec before converting to Python.
        PyBytes::new_with(py, bytes, |out| {
            py.allow_threads(|| self.pixels_into(rect, linear, parallel, out));
            Ok(())
        })
    }
    fn region<'py>(
        &self,
        py: Python<'py>,
        seed: (usize, usize),
        tolerance: u8,
        limit: &[u8],
    ) -> PyResult<Bound<'py, PyBytes>> {
        check(seed.0 < self.w && seed.1 < self.h, "seed outside canvas")?;
        check(
            limit.is_empty() || limit.len() == self.w * self.h,
            "invalid region boundary",
        )?;
        let data = py.allow_threads(|| self.connected(seed, tolerance, limit));
        Ok(PyBytes::new(py, &data))
    }
    #[allow(clippy::too_many_arguments)]
    fn affine(
        &mut self,
        py: Python<'_>,
        data: &[u8],
        size: (usize, usize),
        bounds: (i32, i32, i32, i32),
        inverse: [f64; 6],
        replace: bool,
        lock: bool,
    ) -> PyResult<()> {
        let (w, h) = size;
        check(
            (1..=32768).contains(&w) && (1..=32768).contains(&h) && w * h * 4 == data.len(),
            "invalid raster data",
        )?;
        check(inverse.iter().all(|v| v.is_finite()), "invalid transform")?;
        let (x, y, r, b) = bounds;
        let clip = (
            x.max(0) as usize,
            y.max(0) as usize,
            r.max(0) as usize,
            b.max(0) as usize,
        );
        py.allow_threads(|| self.warp(data, size, clip, inverse, replace, lock));
        Ok(())
    }
    fn paint(
        &mut self,
        py: Python<'_>,
        settings: &str,
        records: &[u8],
        tip: &[u8],
        lock: bool,
        texture: &[u8],
    ) -> PyResult<usize> {
        let brush: brush::Brush =
            serde_json::from_str(settings).map_err(|e| PyValueError::new_err(e.to_string()))?;
        py.allow_threads(|| brush::run(self, &brush, records, tip, lock, texture))
            .map_err(PyValueError::new_err)
    }
    #[pyo3(signature=(source,opacity,mode,parallel,clip=false))]
    fn composite(
        &mut self,
        py: Python<'_>,
        source: &Surface,
        opacity: f32,
        mode: &str,
        parallel: bool,
        clip: bool,
    ) -> PyResult<()> {
        check(compatible(self, source), "different surface dimensions")?;
        check((0.0..=1.).contains(&opacity), "invalid opacity")?;
        let mode: Mode = serde_json::from_value(serde_json::Value::String(mode.into()))
            .map_err(|e| PyValueError::new_err(e.to_string()))?;
        py.allow_threads(|| self.over(source, opacity, mode, clip, parallel));
        Ok(())
    }
    fn mask(&mut self, py: Python<'_>, mask: &[u8], opacity: f32) -> PyResult<()> {
        check(
            (mask.is_empty() || mask.len() == self.w * self.h) && (0.0..=1.).contains(&opacity),
            "invalid mask or opacity",
        )?;
        py.allow_threads(|| self.apply_alpha(mask, opacity));
        Ok(())
    }
    fn write(
        &mut self,
        py: Python<'_>,
        pos: (i32, i32),
        size: (usize, usize),
        data: &[u8],
        replace: bool,
        lock: bool,
    ) -> PyResult<()> {
        let (w, h) = size;
        check(
            w <= 32768 && h <= 32768 && w * h * 4 == data.len(),
            "invalid raster buffer",
        )?;
        py.allow_threads(|| self.paste(pos, w, h, data, replace, lock));
        Ok(())
    }
    #[allow(clippy::too_many_arguments)]
    fn ramp(
        &mut self,
        py: Python<'_>,
        a: (f32, f32),
        b: (f32, f32),
        start: [u8; 4],
        end: [u8; 4],
        radial: bool,
        lock: bool,
    ) -> PyResult<()> {
        check(coords(a) && coords(b), "invalid gradient endpoints")?;
        py.allow_threads(|| self.gradient(a, b, unpack(&start), unpack(&end), radial, lock));
        Ok(())
    }
    #[allow(clippy::too_many_arguments)]
    fn shade(
        &mut self,
        py: Python<'_>,
        a: (f32, f32),
        b: (f32, f32),
        stops: Vec<(f32, [u8; 4])>,
        radial: bool,
        aspect: f32,
        grain: f32,
        seed: u32,
        smooth: bool,
        lock: bool,
        mask: &[u8],
    ) -> PyResult<()> {
        check(
            mask.is_empty() || mask.len() == self.w * self.h,
            "invalid shade mask",
        )?;
        check(coords(a) && coords(b) && a != b, "invalid shade endpoints")?;
        check(
            (2..=256).contains(&stops.len())
                && stops[0].0 == 0.
                && stops.last().unwrap().0 == 1.
                && stops.windows(2).all(|pair| pair[0].0 < pair[1].0),
            "invalid shade stops",
        )?;
        check(
            (0.01..=100.).contains(&aspect) && (0.0..=1.).contains(&grain),
            "invalid shade options",
        )?;
        let palette: Vec<_> = stops.iter().map(|(t, rgba)| (*t, unpack(rgba))).collect();
        py.allow_threads(|| {
            self.shade_pixels(
                a, b, &palette, radial, aspect, grain, seed, smooth, lock, mask,
            )
        });
        Ok(())
    }
    fn fill_path(
        &mut self,
        py: Python<'_>,
        points: Vec<(f32, f32)>,
        color: [u8; 4],
        lock: bool,
    ) -> PyResult<()> {
        check(
            points.len() >= 3 && points.iter().copied().all(coords),
            "expected at least three finite polygon vertices",
        )?;
        py.allow_threads(|| self.polygon(&points, unpack(&color), lock));
        Ok(())
    }
    /// Interpolate an edit against its pre-edit state through an 8-bit selection.
    fn restrict(
        &mut self,
        py: Python<'_>,
        before: &Surface,
        mask: &[u8],
        parallel: bool,
    ) -> PyResult<()> {
        check(
            compatible(self, before) && mask.len() == self.w * self.h,
            "invalid selection",
        )?;
        let (t, w, h, cols) = (self.side, self.w, self.h, self.cols);
        py.allow_threads(|| {
            let restrict_tile = |(i, tile): (usize, &mut surface::Tile)| {
                let old = &before.tiles[i];
                if tile.is_none() && old.is_none() {
                    return;
                }
                if let (Some(a), Some(b)) = (&tile, &old) {
                    if std::sync::Arc::ptr_eq(a, b) {
                        return;
                    }
                }
                let x0 = (i % cols) * t;
                let y0 = (i / cols) * t;
                let dst = std::sync::Arc::make_mut(
                    tile.get_or_insert_with(|| std::sync::Arc::new(vec![CLEAR; t * t])),
                );
                for y in 0..t.min(h - y0) {
                    for x in 0..t.min(w - x0) {
                        let j = y * t + x;
                        let alpha = mask[(y0 + y) * w + x0 + x];
                        if alpha != 255 {
                            dst[j] = color::lerp(
                                old.as_ref().map_or(CLEAR, |a| a[j]),
                                dst[j],
                                alpha as f32 / 255.,
                            );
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
        });
        Ok(())
    }
}

#[pymodule]
fn _native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<Surface>()?;
    m.add_function(wrap_pyfunction!(intersections, m)?)?;
    m.add("ENGINE_VERSION", 1)?;
    Ok(())
}
