mod brush;
mod color;
mod display;
mod idle;
mod observe;
mod preview;
mod region;
mod surface;

use color::{rgba, unpack, Mode, CLEAR};
use pyo3::pybacked::{PyBackedBytes, PyBackedStr};
use pyo3::{exceptions::PyValueError, prelude::*, types::PyBytes};
use surface::{Rect, Surface};

/// Reuse immutable scalar settings across a run of strokes. Pixel buffers
/// belong to the caller and are validated against the recipe on every use.
#[pyclass(frozen, module = "impasto._native")]
struct BrushTemplate(brush::Brush);

#[pymethods]
impl BrushTemplate {
    #[new]
    fn new(settings: &str) -> PyResult<Self> {
        serde_json::from_str(settings)
            .map(Self)
            .map_err(|e| PyValueError::new_err(e.to_string()))
    }
}

#[derive(FromPyObject)]
enum BrushInput {
    Variant((Py<BrushTemplate>, PyBackedStr)),
    Portable(PyBackedStr),
}

impl BrushInput {
    fn resolve(&self) -> Result<brush::Brush, String> {
        match self {
            Self::Variant((base, opacity)) => Ok(brush::Brush {
                // Use the original JSON conversion even at f32 midpoints. A
                // direct Python float cast can round differently on old marks.
                opacity: serde_json::from_str(opacity).map_err(|e| e.to_string())?,
                ..base.get().0.clone()
            }),
            Self::Portable(settings) => serde_json::from_str(settings).map_err(|e| e.to_string()),
        }
    }
}

type BrushPacket = (
    BrushInput,
    PyBackedBytes,
    PyBackedBytes,
    bool,
    PyBackedBytes,
);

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
fn blend_mode(name: &str) -> PyResult<Mode> {
    serde_json::from_value(serde_json::Value::String(name.into()))
        .map_err(|e| PyValueError::new_err(e.to_string()))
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
    fn store_tiles(&self, py: Python<'_>) -> PyResult<idle::StoredSurface> {
        check(self.pickups.is_none(), "unfinished pickup window")?;
        Ok(py.allow_threads(|| idle::StoredSurface::store(self)))
    }
    /// Share only tiles intersecting a read window. Preserve canvas coordinates so
    /// existing masks and group blending still address exactly the same pixels.
    fn window_tiles(&self, area: Rect) -> PyResult<Self> {
        check(valid(self, area), "invalid tile window")?;
        let mut out = Self::empty(self.w, self.h, self.side);
        out.replace_tiles(self, area)?;
        Ok(out)
    }
    /// Restore whole tiles. An empty source slot clears the corresponding
    /// destination slot, and a later brush still gets normal copy-on-write.
    fn replace_tiles(&mut self, source: &Surface, area: Rect) -> PyResult<()> {
        check(
            valid(self, area) && (self.w, self.h, self.side) == (source.w, source.h, source.side),
            "invalid tile replacement",
        )?;
        let first = area.0 / self.side;
        let end = area.2.div_ceil(self.side);
        for row in area.1 / self.side..area.3.div_ceil(self.side) {
            let start = row * self.cols + first;
            let stop = row * self.cols + end;
            self.tiles[start..stop].clone_from_slice(&source.tiles[start..stop]);
        }
        Ok(())
    }
    /// Copy a translated paper region without an 8-bit or colour-space round trip.
    fn blit(&mut self, py: Python<'_>, src: &Surface, dx: i32, dy: i32) {
        py.allow_threads(|| self.translated_copy(src, dx as i64, dy as i64));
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
    #[allow(clippy::too_many_arguments)]
    fn differences(
        &self,
        py: Python<'_>,
        other: &Self,
        area: Rect,
        within: Rect,
        tolerance: u8,
        details: bool,
        parallel: bool,
    ) -> PyResult<observe::Comparison> {
        check(
            (self.w, self.h) == (other.w, other.h),
            "canvas sizes differ",
        )?;
        check(
            valid(self, area) && valid(self, within),
            "invalid comparison bounds",
        )?;
        Ok(py.allow_threads(|| self.compare(other, area, within, tolerance, details, parallel)))
    }
    #[pyo3(signature=(area, size, parallel, *, lanczos_order=None))]
    fn overview<'py>(
        &self,
        py: Python<'py>,
        area: Rect,
        size: (usize, usize),
        parallel: bool,
        lanczos_order: Option<&str>,
    ) -> PyResult<Bound<'py, PyBytes>> {
        check(valid(self, area), "invalid overview bounds")?;
        check(
            size.0 > 0 && size.1 > 0 && size.0 <= area.2 - area.0 && size.1 <= area.3 - area.1,
            "overview must reduce the source",
        )?;
        let vertical_first = match lanczos_order {
            None => None,
            Some("xy") => Some(false),
            Some("yx") => Some(true),
            _ => return Err(PyValueError::new_err("expected Lanczos order xy or yx")),
        };
        PyBytes::new_with(py, size.0 * size.1 * 4, |out| {
            py.allow_threads(|| {
                if let Some(order) = vertical_first {
                    self.display_into(area, size, parallel, order, out);
                } else {
                    self.overview_into(area, size, parallel, out);
                }
            });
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
            (1..=32768).contains(&w)
                && (1..=32768).contains(&h)
                && [w * h * 4, w * h * 8].contains(&data.len()),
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
    #[allow(clippy::too_many_arguments)]
    #[pyo3(signature=(settings, records, tip, lock, texture, selection=None, parallel=true, trace=None))]
    fn paint(
        &mut self,
        py: Python<'_>,
        settings: BrushInput,
        records: &[u8],
        tip: &[u8],
        lock: bool,
        texture: &[u8],
        selection: Option<&[u8]>,
        parallel: bool,
        trace: Option<&mut preview::ViewTrack>,
    ) -> PyResult<usize> {
        let brush = settings.resolve().map_err(PyValueError::new_err)?;
        let batch = brush::Batch {
            brush: &brush,
            tip,
            lock,
            texture,
            selection,
        };
        py.allow_threads(|| match trace {
            Some(track) => track.paint(self, &[(batch, records)], parallel),
            None => batch.run(self, records, parallel),
        })
        .map_err(PyValueError::new_err)
    }
    /// A short sequence can vary its brush without re-entering Python per path.
    /// Single-brush batches and masked marks keep their dedicated entry point.
    #[pyo3(signature=(packets,trace=None))]
    fn paint_series(
        &mut self,
        py: Python<'_>,
        packets: Vec<BrushPacket>,
        trace: Option<&mut preview::ViewTrack>,
    ) -> PyResult<usize> {
        check(
            (1..=brush::SERIES_LIMIT).contains(&packets.len()),
            "invalid brush series length",
        )?;
        py.allow_threads(|| {
            let brushes: Vec<brush::Brush> = packets
                .iter()
                .map(|p| p.0.resolve())
                .collect::<Result<_, _>>()?;
            let sequence: Vec<brush::Packet> = packets
                .iter()
                .zip(&brushes)
                .map(|((_, records, tip, lock, texture), brush)| {
                    (
                        brush::Batch {
                            brush,
                            tip,
                            lock: *lock,
                            texture,
                            selection: None,
                        },
                        &records[..],
                    )
                })
                .collect();
            match trace {
                Some(track) => track.paint(self, &sequence, true),
                None => brush::Batch::series(self, &sequence, true),
            }
        })
        .map_err(PyValueError::new_err)
    }
    #[allow(clippy::too_many_arguments)]
    #[pyo3(signature=(source,opacity,mode,parallel,clip=false,srgb=false))]
    fn composite(
        &mut self,
        py: Python<'_>,
        source: &Surface,
        opacity: f32,
        mode: &str,
        parallel: bool,
        clip: bool,
        srgb: bool,
    ) -> PyResult<()> {
        check(compatible(self, source), "different surface dimensions")?;
        check((0.0..=1.).contains(&opacity), "invalid opacity")?;
        let mode = blend_mode(mode)?;
        py.allow_threads(|| self.over(source, opacity, mode, clip, parallel, srgb));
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
            w <= 32768 && h <= 32768 && [w * h * 4, w * h * 8].contains(&data.len()),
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
    #[pyo3(signature=(before,mask,parallel,srgb=false,amount=1.0))]
    fn restrict(
        &mut self,
        py: Python<'_>,
        before: &Surface,
        mask: &[u8],
        parallel: bool,
        srgb: bool,
        amount: f32,
    ) -> PyResult<()> {
        check(
            compatible(self, before)
                && (0.0..=1.).contains(&amount)
                && (mask.len() == self.w * self.h || (mask.is_empty() && amount < 1.)),
            "invalid selection",
        )?;
        py.allow_threads(|| self.mix_selection(before, mask, parallel, srgb, amount));
        Ok(())
    }
}

#[pymodule]
fn _native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<BrushTemplate>()?;
    m.add_class::<Surface>()?;
    m.add_class::<brush::demand::WetWindow>()?;
    m.add_class::<idle::StoredSurface>()?;
    m.add("SERIES_LIMIT", brush::SERIES_LIMIT)?;
    m.add_class::<preview::ViewTrack>()?;
    m.add_function(wrap_pyfunction!(intersections, m)?)?;
    m.add("ENGINE_VERSION", 1)?;
    Ok(())
}
