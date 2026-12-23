//! Lossless backing for idle renderer entries. The live canvas only ever
//! sees ordinary, editable float tiles. Nothing here goes into a project.

use crate::color::{Pixel, CLEAR};
use crate::surface::{Rect, Surface};
use crate::tile::Pixels;
use pyo3::prelude::*;
use rayon::prelude::*;
use std::sync::Arc;

enum Block {
    Solid(Pixel),
    Sparse(Box<[(u32, u32)]>, Box<[Pixel]>),
    Shared(Arc<Pixels>),
}

fn clear(pixel: &Pixel) -> bool {
    pixel.map(f32::to_bits) == [0; 4]
}

impl Block {
    fn store(pixels: &Arc<Pixels>) -> Self {
        let first = pixels[0];
        if pixels
            .iter()
            .all(|p| p.map(f32::to_bits) == first.map(f32::to_bits))
        {
            return Self::Solid(first);
        }
        // Keep dense tiles shared. Dropping an opaque alpha channel saves
        // 25% at rest but forces a full allocation on every read or trial.
        // Index transparent gaps only when the runs save space after indexing.
        let empty = pixels.iter().filter(|p| clear(p)).count();
        if empty < pixels.len() / 4 {
            return Self::Shared(pixels.clone());
        }
        let mut spans = Vec::new();
        let mut data = Vec::with_capacity(pixels.len() - empty);
        let mut i = 0;
        while i < pixels.len() {
            if clear(&pixels[i]) {
                i += 1;
                continue;
            }
            let start = i;
            while i < pixels.len() && !clear(&pixels[i]) {
                i += 1;
            }
            spans.push((start as u32, (i - start) as u32));
            data.extend_from_slice(&pixels[start..i]);
        }
        Self::Sparse(spans.into_boxed_slice(), data.into_boxed_slice())
    }

    fn restore(&self, len: usize) -> Arc<Pixels> {
        Arc::new(match self {
            Self::Shared(data) => return data.clone(),
            Self::Solid(p) => Pixels::filled(len, *p),
            Self::Sparse(spans, data) => {
                let mut pixels = Pixels::filled(len, CLEAR);
                let mut offset = 0;
                for &(start, count) in spans {
                    let (i, n) = (start as usize, count as usize);
                    pixels[i..i + n].copy_from_slice(&data[offset..offset + n]);
                    offset += n;
                }
                pixels
            }
        })
    }
}

#[pyclass(frozen, module = "impasto._native")]
pub(crate) struct StoredSurface {
    size: (usize, usize, usize),
    clip: Rect,
    tiles: Vec<(usize, Block)>,
}

impl StoredSurface {
    pub(crate) fn store(s: &Surface) -> Self {
        let tiles = s
            .tiles
            .par_iter()
            .enumerate()
            .filter_map(|(i, tile)| tile.as_ref().map(|pixels| (i, Block::store(pixels))))
            .collect();
        Self {
            size: (s.w, s.h, s.side),
            clip: s.clip,
            tiles,
        }
    }

    fn expand(&self, area: Option<Rect>) -> Surface {
        let (w, h, t) = self.size;
        let mut result = Surface::empty(w, h, t);
        result.clip = self.clip;
        // The destination keeps its canvas coordinates. For a point or crop
        // only restore overlapping tiles, leaving all other slots empty.
        let cols = result.cols;
        let cells: Vec<_> = self
            .tiles
            .par_iter()
            .filter(|(i, _)| {
                area.is_none_or(|(l, top, r, b)| {
                    let x = i % cols * t;
                    let y = i / cols * t;
                    x < r && y < b && x + t > l && y + t > top
                })
            })
            .map(|(i, tile)| (*i, tile.restore(t * t)))
            .collect();
        for (i, cell) in cells {
            result.tiles[i] = Some(cell);
        }
        result
    }
}

#[pymethods]
impl StoredSurface {
    #[pyo3(signature=(area=None))]
    fn restore(&self, py: Python<'_>, area: Option<Rect>) -> Surface {
        py.allow_threads(|| self.expand(area))
    }
    fn tile_count(&self) -> usize {
        self.tiles.len()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn stored_tiles_are_bit_exact_and_restores_are_independent() {
        let mut original = Surface::empty(63, 23, 16);
        let solid = [0.13, 0.2, 0.7, 0.875];
        let mut sparse = vec![CLEAR; 256];
        sparse[0] = [-0.0, 0., 0., 0.];
        sparse[16..48].fill(solid);
        sparse[255] = [f32::from_bits(1), 0., 0., 0.5];
        let opaque: Vec<Pixel> = (0..256).map(|i| [i as f32 / 256., 0.6, 0.2, 1.]).collect();
        let mut dense = opaque.clone();
        dense[120] = solid;
        for (i, pixels) in [vec![solid; 256], opaque, sparse, dense]
            .into_iter()
            .enumerate()
        {
            original.tiles[i] = Some(Arc::new(Pixels::copy(&pixels)));
        }
        original.tiles[7] = Some(Arc::new(Pixels::filled(256, CLEAR)));
        original.clip = (2, 1, 62, 21);
        let stored = StoredSurface::store(&original);
        assert!(matches!(stored.tiles[0].1, Block::Solid(_)));
        assert!(matches!(stored.tiles[1].1, Block::Shared(_)));
        assert!(matches!(stored.tiles[2].1, Block::Sparse(_, _)));
        assert!(matches!(stored.tiles[3].1, Block::Shared(_)));
        let restored = stored.expand(None);
        for i in [1, 3] {
            assert!(Arc::ptr_eq(
                original.tiles[i].as_ref().unwrap(),
                restored.tiles[i].as_ref().unwrap(),
            ));
        }
        let verify = |surface: &Surface| {
            assert_eq!(surface.clip, original.clip);
            for (expected, actual) in original.tiles.iter().zip(&surface.tiles) {
                assert_eq!(expected.is_some(), actual.is_some());
                if let (Some(a), Some(b)) = (expected, actual) {
                    assert!(a
                        .iter()
                        .zip(b.iter())
                        .all(|(p, q)| p.map(f32::to_bits) == q.map(f32::to_bits)));
                }
            }
        };
        let mut edit = stored.expand(None);
        verify(&edit);
        edit.visit(edit.clip, |_, _, row| row.fill(CLEAR));
        verify(&stored.expand(None));
        let crop = stored.expand(Some((31, 4, 36, 19)));
        assert_eq!(crop.allocated(), 2);
        assert_eq!(crop.pixel(31, 4), original.pixel(31, 4));
        assert_eq!(crop.pixel(32, 1), original.pixel(32, 1));
        assert_eq!(crop.pixel(3, 1), CLEAR);
    }
}
