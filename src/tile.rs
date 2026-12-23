//! A tile is a fixed-size buffer. Arc in the surface owns sharing and
//! copy-on-write. Only the storage of a large Windows tile differs.
use crate::color::Pixel;
use std::ops::{Deref, DerefMut};

pub(crate) struct Pixels(Storage);

enum Storage {
    Heap(Vec<Pixel>),
    #[cfg(all(windows, target_pointer_width = "64"))]
    Pages(vm::Pages),
}

impl Pixels {
    pub(crate) fn filled(len: usize, value: Pixel) -> Self {
        #[cfg(all(windows, target_pointer_width = "64"))]
        if let Some(mut pages) = vm::Pages::new(len) {
            // Preserve -0.0 and every other bit pattern when restoring a solid tile.
            if value.map(f32::to_bits) != [0; 4] {
                pages.as_mut_slice().fill(value);
            }
            return Self(Storage::Pages(pages));
        }
        Self(Storage::Heap(vec![value; len]))
    }

    pub(crate) fn copy(pixels: &[Pixel]) -> Self {
        #[cfg(all(windows, target_pointer_width = "64"))]
        if let Some(mut pages) = vm::Pages::new(pixels.len()) {
            pages.as_mut_slice().copy_from_slice(pixels);
            return Self(Storage::Pages(pages));
        }
        Self(Storage::Heap(pixels.to_vec()))
    }
}

impl Clone for Pixels {
    fn clone(&self) -> Self {
        Self::copy(self)
    }
}

impl Deref for Pixels {
    type Target = [Pixel];
    #[inline]
    fn deref(&self) -> &[Pixel] {
        match &self.0 {
            Storage::Heap(v) => v,
            #[cfg(all(windows, target_pointer_width = "64"))]
            Storage::Pages(p) => p.as_slice(),
        }
    }
}

impl DerefMut for Pixels {
    #[inline]
    fn deref_mut(&mut self) -> &mut [Pixel] {
        match &mut self.0 {
            Storage::Heap(v) => v,
            #[cfg(all(windows, target_pointer_width = "64"))]
            Storage::Pages(p) => p.as_mut_slice(),
        }
    }
}

#[cfg(all(windows, target_pointer_width = "64"))]
mod vm {
    use super::Pixel;
    use std::{alloc::Layout, ffi::c_void, ptr::NonNull};

    #[link(name = "kernel32")]
    unsafe extern "system" {
        fn VirtualAlloc(addr: *mut c_void, size: usize, flags: u32, access: u32) -> *mut c_void;
        fn VirtualFree(addr: *mut c_void, size: usize, how: u32) -> i32;
    }

    pub(super) struct Pages(NonNull<[Pixel]>);

    // SAFETY: Pages owns the whole mapping, is not Clone, and only lends
    // slices through shared or exclusive borrows. Pixel is [f32; 4].
    unsafe impl Send for Pages {}
    unsafe impl Sync for Pages {}

    impl Pages {
        pub(super) fn new(len: usize) -> Option<Self> {
            // Canvas tile sides are powers of two. Starting at side 64 a
            // tile occupies whole 64 KiB allocation units. Smaller tiles
            // and unsuccessful reservations keep the ordinary heap path.
            let bytes = Layout::array::<Pixel>(len).ok()?.size();
            if bytes < 64 * 1024 {
                return None;
            }
            const RESERVE_COMMIT: u32 = 0x2000 | 0x1000;
            const READ_WRITE: u32 = 0x04;
            // SAFETY: A fresh nonzero mapping is page aligned, private and
            // zero initialized (all bits zero is CLEAR for [f32; 4]). Layout
            // checks the entire slice fits within isize::MAX.
            let ptr =
                unsafe { VirtualAlloc(std::ptr::null_mut(), bytes, RESERVE_COMMIT, READ_WRITE) };
            let base = NonNull::new(ptr.cast::<Pixel>())?;
            Some(Self(NonNull::slice_from_raw_parts(base, len)))
        }
        pub(super) fn as_slice(&self) -> &[Pixel] {
            // SAFETY: The allocation is initialized and lives at least as long as self.
            unsafe { self.0.as_ref() }
        }
        pub(super) fn as_mut_slice(&mut self) -> &mut [Pixel] {
            // SAFETY: Only the unique owner can create this exclusive slice.
            unsafe { self.0.as_mut() }
        }
    }

    impl Drop for Pages {
        fn drop(&mut self) {
            const RELEASE: u32 = 0x8000;
            // SAFETY: This is the original base, released once after all borrows end.
            let result = unsafe { VirtualFree(self.0.as_ptr().cast::<c_void>(), 0, RELEASE) };
            debug_assert_ne!(result, 0);
        }
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    use crate::color::CLEAR;
    use std::sync::Arc;

    #[test]
    fn clones_own_their_pixels_across_threads_and_preserve_bits() {
        // The expanded cache budget charges three words plus the two Arc counts.
        assert_eq!(size_of::<Pixels>(), 3 * size_of::<usize>());
        let value = [-0.0, f32::from_bits(1), 0.75, 1.0];
        for len in [1, 32 * 32, 64 * 64, 128 * 128, 256 * 256] {
            let empty = Pixels::filled(len, CLEAR);
            assert!(empty.iter().all(|p| p.map(f32::to_bits) == [0; 4]));
            let pixels = Arc::new(Pixels::filled(len, value));
            let mut fork = Arc::clone(&pixels);
            let copy = std::thread::spawn(move || {
                Arc::make_mut(&mut fork)[len - 1] = CLEAR;
                fork
            })
            .join()
            .unwrap();
            let expected = value.map(f32::to_bits);
            assert!(pixels.iter().all(|p| p.map(f32::to_bits) == expected));
            assert!(copy[..len - 1]
                .iter()
                .all(|p| p.map(f32::to_bits) == expected));
            assert_eq!(copy[len - 1], CLEAR);
        }
    }

    #[cfg(all(windows, target_pointer_width = "64"))]
    #[test]
    fn only_large_tiles_use_private_pages() {
        assert!(matches!(Pixels::filled(1024, CLEAR).0, Storage::Heap(_)));
        assert!(matches!(Pixels::filled(4096, CLEAR).0, Storage::Pages(_)));
        assert!(vm::Pages::new(usize::MAX).is_none());
    }
}
