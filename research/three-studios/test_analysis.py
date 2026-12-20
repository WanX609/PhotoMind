"""Run with python -m unittest discover -s research/three-studios."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from aggregate import high, source_files, total
from metrics import Reference, changed_pixels, dollars, lab, revision, ssim
from PIL import Image


class Measures(unittest.TestCase):
    def test_images(self):
        a = np.arange(100).reshape(10, 10) / 100
        self.assertAlmostEqual(ssim(a, a), 1)
        self.assertLess(ssim(a, 1 - a), 0)
        np.testing.assert_allclose(
            lab(np.array([[0, 0, 0], [1, 1, 1]])), [[0, 0, 0], [100, 0, 0]], atol=0.0001
        )

    def test_units(self):
        usage = {
            "input_tokens": 1000,
            "cached_input_tokens": 400,
            "output_tokens": 50,
            "reasoning_output_tokens": 30,
        }
        self.assertAlmostEqual(dollars(usage), 0.00696)
        self.assertIsNone(dollars({**usage, "cache_write_input_tokens": 10}))
        self.assertIsNone(dollars({}))
        self.assertIsNone(total([3, None]))
        self.assertEqual(high([0, None]), 0)
        self.assertIsNone(high([None, None]))

    def test_exclude_disposable_cache(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / ".cache").mkdir()
            (root / ".cache/composite.png").touch()
            (root / "doc.json").touch()
            self.assertEqual(source_files(root), [root / "doc.json"])

    def test_reference_and_local_change(self):
        with TemporaryDirectory() as folder:
            a, b = Path(folder) / "a.png", Path(folder) / "b.png"
            x = Image.new("RGB", (1200, 800), "white")
            x.paste("black", (5, 5, 105, 105))
            x.save(a)
            self.assertEqual(
                Reference(a).measure(a), {"ssim": 1, "deltaE": 0, "texture": 1, "close": True}
            )
            x.paste("black", (100, 200, 220, 280))
            x.save(b)
            self.assertEqual(revision(a, b), {"changed": 1, "bbox": [100, 200, 220, 280]})

    def test_change_mask_threshold_and_alpha(self):
        with TemporaryDirectory() as folder:
            a, b = Path(folder) / "a.png", Path(folder) / "b.png"
            x = Image.new("RGBA", (1200, 800), "white")
            x.save(a)
            x.putpixel((1, 1), (252, 255, 255, 255))
            x.putpixel((2, 1), (255, 251, 255, 255))
            x.putpixel((3, 1), (0, 0, 0, 0))
            x.save(b)
            mask = changed_pixels(a, b)
            self.assertEqual(mask.sum(), 1)
            self.assertTrue(mask[1, 2])
            Image.fromarray(mask).save(b)
            with Image.open(b) as replay:
                np.testing.assert_array_equal(np.asarray(replay), mask)


if __name__ == "__main__":
    unittest.main()
