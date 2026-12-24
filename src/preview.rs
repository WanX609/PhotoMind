//! A disposable, seekable viewport for one paint layer. Native, linear painting
//! always happens first. Only actually changed runs in its RGBA overview enter
//! this stream. The same XOR run goes forwards and backwards, even for wet paint.
use crate::{
    check,
    color::{blend, blend_srgb, rgba, scale, unpack},
    surface::Surface,
};
use pyo3::{prelude::*, types::PyBytes};

type Bounds = (i64, i64, i64, i64);
type ViewPatch<'py> = ((usize, usize), (usize, usize), Bound<'py, PyBytes>);
type Overlay<'py> = (PyRef<'py, Surface>, String);
const MAX_WORDS: usize = 32 * 1024 * 1024;
const MAX_STEPS: usize = 1_000_000;

#[pyclass(module = "impasto._native")]
pub struct ViewTrack {
    source: (usize, usize),
    size: (usize, usize),
    // Each step is a word count followed by [linear offset, length, XOR...].
    words: Vec<u32>,
    starts: Vec<usize>,
    pixels: Vec<u32>,
    scratch: Vec<u8>,
    cursor: usize,
}

impl ViewTrack {
    pub(crate) fn paint(
        &mut self,
        layer: &mut Surface,
        packets: &[crate::brush::Packet<'_>],
        parallel: bool,
    ) -> Result<usize, String> {
        if self.source != (layer.w, layer.h) || self.cursor + 1 != self.starts.len() {
            return Err("invalid recording state".into());
        }
        // A viewport pixel averages a whole source cell, with one additional
        // cell on each edge. Reserve the sampling neighbourhood too, so no
        // early preview can see a later stroke on a neighbouring tile.
        let margin = 3 * layer
            .w
            .div_ceil(self.size.0)
            .max(layer.h.div_ceil(self.size.1))
            + 1;
        crate::brush::Batch::schedule(
            layer,
            packets,
            parallel,
            margin,
            Some(&mut |s, (l, t, r, b)| {
                // Keep painting the editable surface if a display budget runs out.
                if self.footprint().is_some() {
                    self.record(s, (l as i64, t as i64, r as i64, b as i64));
                }
            }),
        )
    }

    fn window(&self, bounds: Bounds) -> (usize, usize, usize, usize) {
        let (w, h) = self.size;
        let span = |low: i64, high: i64, scale: usize, n: usize| {
            let a = (low.clamp(0, scale as i64) as usize * n / scale).saturating_sub(1);
            let b = ((high.clamp(0, scale as i64) as usize * n).div_ceil(scale) + 1).min(n);
            (a, b)
        };
        let (l, r) = span(bounds.0, bounds.2, self.source.0, w);
        let (t, b) = span(bounds.1, bounds.3, self.source.1, h);
        (l, t, r, b)
    }

    fn record(&mut self, s: &Surface, bounds: Bounds) {
        let (w, h) = self.size;
        let (l, t, r, b) = self.window(bounds);
        let first = self.words.len();
        self.words.push(0);
        self.pixels.resize(w * h, 0);
        if bounds.0 < bounds.2 && bounds.1 < bounds.3 && l < r && t < b {
            let width = r - l;
            self.scratch.resize(width * (b - t) * 4, 0);
            s.overview_region(
                (0, 0, s.w, s.h),
                self.size,
                (l, t, r, b),
                width * (b - t) > 65536,
                &mut self.scratch,
            );
            for (row, data) in self.scratch.chunks_exact(width * 4).enumerate() {
                let offset = (row + t) * w + l;
                let mut run = None;
                for (x, bytes) in data.as_chunks::<4>().0.iter().enumerate() {
                    let p = &mut self.pixels[offset + x];
                    let v = u32::from_le_bytes(*bytes);
                    if v == *p {
                        run = None;
                        continue;
                    }
                    let len = *run.get_or_insert_with(|| {
                        self.words.extend([(offset + x) as u32, 0]);
                        self.words.len() - 1
                    });
                    self.words[len] += 1;
                    self.words.push(*p ^ v);
                    *p = v;
                }
            }
        }
        self.words[first] = (self.words.len() - first - 1) as u32;
        self.starts.push(self.words.len());
        self.cursor += 1;
    }

    fn jump(&mut self, step: usize) {
        if step == self.cursor {
            return;
        }
        // XOR commutes, so a reverse jump can also read sequentially.
        if self.starts[step] < self.starts[self.cursor] / 2 {
            self.pixels.fill(0);
            self.cursor = 0;
        }
        self.pixels.resize(self.size.0 * self.size.1, 0);
        let lo = step.min(self.cursor);
        let hi = step.max(self.cursor);
        for edges in self.starts[lo..=hi].windows(2) {
            let mut ops = &self.words[edges[0] + 1..edges[1]];
            while !ops.is_empty() {
                let x = ops[0] as usize;
                let n = ops[1] as usize;
                for (p, d) in self.pixels[x..x + n].iter_mut().zip(&ops[2..2 + n]) {
                    *p ^= *d;
                }
                ops = &ops[2 + n..];
            }
        }
        self.cursor = step;
    }

    // The on-disk cache is untrusted. Check every run before allowing
    // the same fast seek path as an in-process recording.
    fn parse(&mut self, data: &[u8], steps: usize) -> bool {
        let (words, tail) = data.as_chunks::<4>();
        if !tail.is_empty() || words.len() > MAX_WORDS || steps > MAX_STEPS || steps > words.len() {
            return false;
        }
        let mut starts = Vec::with_capacity(steps + 1);
        starts.push(0);
        let mut i = 0;
        let read = |j: usize| u32::from_le_bytes(words[j]) as usize;
        for _ in 0..steps {
            if i == words.len() {
                return false;
            }
            let end = i + 1 + read(i);
            if end > words.len() {
                return false;
            }
            i += 1;
            while i < end {
                if end - i < 2 {
                    return false;
                }
                let (x, n) = (read(i), read(i + 1));
                if n == 0 || n > end - i - 2 || x + n > self.size.0 * self.size.1 {
                    return false;
                }
                i += 2 + n;
            }
            starts.push(i);
        }
        if i != words.len() {
            return false;
        }
        self.words = words.iter().map(|b| u32::from_le_bytes(*b)).collect();
        self.starts = starts;
        self.release();
        true
    }
}

#[pymethods]
impl ViewTrack {
    #[new]
    fn new(source: (usize, usize), size: (usize, usize)) -> PyResult<Self> {
        let (w, h) = size;
        check(
            w > 0
                && h > 0
                && source.0 <= 32768
                && source.1 <= 32768
                && w <= source.0
                && h <= source.1
                && w * h <= 2_000_000,
            "invalid viewport dimensions",
        )?;
        Ok(Self {
            source,
            size,
            words: vec![],
            starts: vec![0],
            pixels: vec![],
            cursor: 0,
            scratch: vec![],
        })
    }
    #[getter]
    fn footprint(&self) -> Option<usize> {
        (self.words.len() < MAX_WORDS && self.cursor < MAX_STEPS)
            .then_some(self.words.len() * 4 + self.cursor * std::mem::size_of::<usize>())
    }

    /// A small, absolute update from a layer the editor has already painted.
    /// The same sampling grid as record() keeps fractional edges aligned.
    /// Do not mutate the original trace: it can belong to a saved revision.
    fn patch<'py>(
        &self,
        py: Python<'py>,
        layer: &Surface,
        area: Bounds,
        budget: usize,
    ) -> PyResult<Option<ViewPatch<'py>>> {
        check(
            self.source == (layer.w, layer.h),
            "invalid patch dimensions",
        )?;
        let (l, t, r, b) = self.window(area);
        if l >= r || t >= b || area.0 >= area.2 || area.1 >= area.3 {
            return Ok(None);
        }
        let size = (r - l, b - t);
        let bytes = 4 * size.0 * size.1;
        if bytes > budget {
            return Ok(None);
        }
        let data = PyBytes::new_with(py, bytes, |out| {
            py.allow_threads(|| {
                layer.overview_region(
                    (0, 0, layer.w, layer.h),
                    self.size,
                    (l, t, r, b),
                    bytes > 262144,
                    out,
                )
            });
            Ok(())
        })?;
        Ok(Some(((l, t), size, data)))
    }

    fn append(&mut self, py: Python<'_>, layer: &Surface, area: Bounds) -> PyResult<usize> {
        check(
            self.source == (layer.w, layer.h)
                && self.cursor + 1 == self.starts.len()
                && self.cursor < MAX_STEPS
                && self.words.len() < MAX_WORDS,
            "invalid recording state",
        )?;
        let prior = self.words.len();
        py.allow_threads(|| self.record(layer, area));
        check(self.words.len() <= MAX_WORDS, "viewport history too large")?;
        Ok((self.words.len() - prior) * 4 + std::mem::size_of::<usize>())
    }

    fn release(&mut self) {
        self.scratch = Vec::new();
        self.pixels = Vec::new();
        self.cursor = 0;
    }
    fn finish(&mut self) {
        self.release();
        self.words.shrink_to_fit();
        self.starts.shrink_to_fit();
    }
    fn store<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyBytes>> {
        PyBytes::new_with(py, self.words.len() * 4, |bytes| {
            py.allow_threads(|| {
                for (b, word) in bytes.as_chunks_mut::<4>().0.iter_mut().zip(&self.words) {
                    *b = word.to_le_bytes();
                }
            });
            Ok(())
        })
    }
    fn restore(&mut self, py: Python<'_>, data: &[u8], steps: usize) -> PyResult<()> {
        check(
            py.allow_threads(|| self.parse(data, steps)),
            "invalid preview data",
        )
    }

    /// Project a bounded sequence of layer changes onto an unchanged stack.
    /// Use the same working space as Surface::over. The viewer receives
    /// absolute display pixels, never XORs against a canvas's premultiplied bytes.
    #[allow(clippy::too_many_arguments)]
    #[pyo3(signature=(steps, budget, below, layer, above, srgb=false))]
    fn forward<'py>(
        &mut self,
        py: Python<'py>,
        steps: (usize, usize),
        budget: usize,
        below: &Surface,
        layer: (String, f32, pyo3::pybacked::PyBackedBytes),
        above: Vec<Overlay<'_>>,
        srgb: bool,
    ) -> PyResult<(usize, Bound<'py, PyBytes>)> {
        let composite = if srgb { blend_srgb } else { blend };
        let (start, limit) = steps;
        let (w, h) = self.size;
        let (mode, opacity, mask) = layer;
        check(
            start <= limit && limit < self.starts.len() && limit - start <= 2048,
            "invalid preview range",
        )?;
        check(
            budget <= 4 * 1024 * 1024
                && (below.w, below.h) == self.size
                && (mask.is_empty() || mask.len() == w * h)
                && (0.0..=1.).contains(&opacity)
                && above.len() <= 8
                && above.iter().all(|(s, _)| (s.w, s.h) == self.size),
            "invalid preview stack",
        )?;
        let mode = crate::blend_mode(&mode)?;
        let overlay = above
            .iter()
            .map(|(s, name)| Ok((&**s, crate::blend_mode(name)?)))
            .collect::<PyResult<Vec<_>>>()?;
        // Stop on a whole action. One excessively large stroke takes the
        // normal single-frame path and cannot grow the read-ahead budget.
        let first = self.starts[start];
        let count = self.starts[start + 1..limit + 1]
            .partition_point(|&offset| offset - first <= budget / 4);
        let length = self.starts[start + count] - first;
        let bytes = PyBytes::new_with(py, length * 4, |bytes| {
            if count == 0 {
                return Ok(());
            }
            py.allow_threads(|| {
                self.jump(start);
                self.pixels.resize(w * h, 0);
                let mut out = bytes.as_chunks_mut::<4>().0.iter_mut();
                let mut emit = |v: u32| out.next().unwrap().copy_from_slice(&v.to_le_bytes());
                for edges in self.starts[start..=start + count].windows(2) {
                    let mut ops = &self.words[edges[0] + 1..edges[1]];
                    emit(ops.len() as u32);
                    while !ops.is_empty() {
                        let (offset, n) = (ops[0] as usize, ops[1] as usize);
                        emit(ops[0]);
                        emit(ops[1]);
                        for (j, &delta) in ops[2..2 + n].iter().enumerate() {
                            let i = offset + j;
                            let (x, y) = (i % w, i / w);
                            self.pixels[i] ^= delta;
                            let ink = unpack(&self.pixels[i].to_le_bytes());
                            let a = if mask.is_empty() {
                                1.0
                            } else {
                                mask[i] as f32 / 255.0
                            };
                            let mut p =
                                composite(below.pixel(x, y), scale(ink, a * opacity), mode, false);
                            for &(surface, m) in &overlay {
                                p = composite(p, surface.pixel(x, y), m, false);
                            }
                            emit(u32::from_le_bytes(rgba(p)));
                        }
                        ops = &ops[2 + n..];
                    }
                }
                self.cursor = start + count;
            });
            Ok(())
        })?;
        Ok((count, bytes))
    }
    fn frame(&mut self, py: Python<'_>, step: usize, tile: usize) -> PyResult<Surface> {
        check(
            step < self.starts.len() && tile.is_power_of_two() && (16..=256).contains(&tile),
            "invalid preview index or tile",
        )?;
        Ok(py.allow_threads(|| {
            self.jump(step);
            let (w, h) = self.size;
            let mut out = Surface::empty(w, h, tile);
            if step == 0 {
                return out;
            }
            // Only unpack after applying the XOR stream in order. Each band
            // owns complete tile rows and can skip untouched spans.
            let draw = |band: &mut Surface| {
                for y in band.clip.1..band.clip.3 {
                    let row = &self.pixels[y * w..(y + 1) * w];
                    for (i, cell) in row.chunks(tile).enumerate() {
                        if cell.iter().all(|&v| v == 0) {
                            continue;
                        }
                        let start = i * tile;
                        band.visit((start, y, start + cell.len(), y + 1), |x, _, dst| {
                            for (pix, src) in dst.iter_mut().zip(&row[x..]) {
                                *pix = unpack(&src.to_le_bytes());
                            }
                        })
                    }
                }
                0
            };
            if w * h >= 65536 && out.can_split_rows() {
                out.parallel_rows(0, h, rayon::current_num_threads(), draw);
            } else {
                draw(&mut out);
            }
            out
        }))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reverse_is_exact_at_fractional_scale() {
        let mut s = Surface::empty(101, 79, 16);
        let mut p = ViewTrack::new((101, 79), (43, 37)).unwrap();
        let mut expected = vec![vec![0; 43 * 37]];
        for n in 0..71 {
            let (x, y) = (n * 21 % 101, n * 3 % 79);
            s.visit((x, y, x + 6, y + 7), |_, _, row| {
                row.fill([0.4, 0.1, 0.2, 0.5])
            });
            p.record(&s, (x as i64, y as i64, (x + 6) as i64, (y + 7) as i64));
            let mut pixels = vec![0; 43 * 37 * 4];
            s.overview_into((0, 0, 101, 79), (43, 37), false, &mut pixels);
            expected.push(
                pixels
                    .as_chunks::<4>()
                    .0
                    .iter()
                    .map(|b| u32::from_le_bytes(*b))
                    .collect(),
            );
        }
        let bytes: Vec<u8> = p.words.iter().flat_map(|v| v.to_le_bytes()).collect();
        assert!(p.parse(&bytes, 71));
        for n in [71, 70, 2, 0, 34, 11, 64, 1, 56, 4, 50] {
            p.jump(n);
            assert_eq!(p.pixels, expected[n]);
        }
    }

    #[test]
    fn damaged_runs_cannot_escape_the_preview() {
        let mut p = ViewTrack::new((200, 200), (10, 10)).unwrap();
        for bad in [
            vec![3u32, 100, 1, 7],
            vec![300, 1, 1],
            vec![2, 0, 1],
            vec![1],
            vec![0, 0],
            vec![2, 0, 0],
        ] {
            let bytes: Vec<u8> = bad.iter().flat_map(|v| v.to_le_bytes()).collect();
            assert!(!p.parse(&bytes, 1));
        }
    }
}
