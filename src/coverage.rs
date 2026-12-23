//! Packed page geometry for region queries and cold-layer scheduling.
use super::{check, grid_size};
use pyo3::{prelude::*, pybacked::PyBackedBytes};

fn rectangles(bytes: &[u8]) -> PyResult<impl Iterator<Item = [i32; 4]> + '_> {
    let (records, tail) = bytes.as_chunks::<16>();
    check(tail.is_empty(), "invalid packed rectangles")?;
    Ok(records.iter().map(|r| {
        let (words, _) = r.as_chunks::<4>();
        std::array::from_fn(|i| i32::from_le_bytes(words[i]))
    }))
}

/// Scan packed operation bounds without materializing Python objects for non-hits.
#[pyfunction]
pub fn intersections(bounds: &[u8], area: (i32, i32, i32, i32)) -> PyResult<Vec<usize>> {
    let (x, y, right, bottom) = area;
    Ok(rectangles(bounds)?
        .enumerate()
        .filter_map(|(i, [a, b, r, s])| (a < right && b < bottom && r > x && s > y).then_some(i))
        .collect())
}

// The tile interval [x, right) can straddle several 64-bit words. Keep
// existing marks in both end words, even if both endpoints share a word.
fn cover(row: &mut [u64], x: usize, right: usize) {
    let low = u64::MAX << (x % 64);
    let high = u64::MAX >> (63 - (right - 1) % 64);
    match &mut row[x / 64..=(right - 1) / 64] {
        [word] => *word |= low & high,
        [first, middle @ .., last] => {
            *first |= low;
            middle.fill(u64::MAX);
            *last |= high;
        }
        [] => unreachable!("nonempty tile interval"),
    }
}

/// Each page supplies its existing search index and a flag for marks that
/// cannot be bounded independently of the original paper. Iterate lazily so
/// the owner can cancel between pages without materializing a whole layer.
#[pyfunction]
pub fn layer_cost(
    size: (usize, usize, usize),
    sparse: bool,
    pages: &Bound<'_, PyAny>,
) -> PyResult<(i128, usize)> {
    let (w, h, tile) = size;
    let (cols, rows) = grid_size(w, h, tile)?;
    let stride = cols.div_ceil(64);
    let mut bits = if sparse {
        vec![0u64; stride * rows]
    } else {
        Vec::new()
    };
    let mut work = 0i128;
    let mut full = false;
    let (mut left, mut top, mut right, mut bottom) = (cols, rows, 0, 0);
    for item in pages.try_iter()? {
        let (data, unbounded): (PyBackedBytes, bool) = item?.extract()?;
        full |= unbounded;
        for [x, y, r, b] in rectangles(&data)? {
            // Priority includes overdraw, even if we already charge the full
            // layer. Widen before subtraction for off-paper coordinates.
            work += (r as i128 - x as i128) * (b as i128 - y as i128);
            if full {
                continue;
            }
            let (x, r) = (x.max(0) as usize, r.clamp(0, w as i32) as usize);
            let (y, b) = (y.max(0) as usize, b.clamp(0, h as i32) as usize);
            if x >= r || y >= b {
                continue;
            }
            let (x, r, y, b) = (x / tile, r.div_ceil(tile), y / tile, b.div_ceil(tile));
            if x == 0 && y == 0 && r == cols && b == rows {
                full = true;
            } else if sparse {
                for row in bits[y * stride..b * stride].chunks_exact_mut(stride) {
                    cover(row, x, r);
                }
            } else {
                left = left.min(x);
                right = right.max(r);
                top = top.min(y);
                bottom = bottom.max(b);
            }
        }
    }
    if full {
        return Ok((work, rows * cols));
    }
    if !sparse {
        return Ok((
            work,
            right.saturating_sub(left) * bottom.saturating_sub(top),
        ));
    }
    Ok((work, bits.iter().map(|x| x.count_ones() as usize).sum()))
}
