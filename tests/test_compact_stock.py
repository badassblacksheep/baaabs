"""Compare the CPU still renderer's punch mask to the physical McNICHOLS hole centers."""
import ctypes
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools/disco'))
from glb_scene import PUNCHED_STOCK, stock_punch


class CompactStockTest(unittest.TestCase):
    def test_fixed_punch_radius_at_both_stock_edges_and_distant_lod(self):
        spec = json.loads((ROOT / 'site/assets/panel-skin.json').read_text())
        stock = stock_punch(spec)
        size = 128
        # Four inches square per view, with one triangle covering the whole image.
        extent = .1016
        triangle = np.array([[0, 0, 1], [size*2, 0, 1], [0, size*2, 1]], np.float32)
        color = np.ones(4, np.float32)
        pixels = np.zeros((size, size, 4), np.uint8)
        depth = np.empty((size, size), np.float32)
        material = np.array([PUNCHED_STOCK], np.int32)
        # Independent catalog dimensions and an explicit list of punch centers.
        pitch = .6875 * .0254
        across = pitch * np.sqrt(3) / 2
        radius = .25 * .0254
        width, length = 48*.0254, 120*.0254
        first = (width - 79 * across) / 2
        grid_y, grid_x = (np.indices((size, size)) + .5) * extent / size

        with tempfile.TemporaryDirectory() as work:
            lib = Path(work) / 'raster.so'
            subprocess.run(['cc', '-shared', '-fPIC', '-O2', str(ROOT/'tools/disco/raster.c'),
                            '-o', str(lib), '-lm'], check=True)
            raster = ctypes.CDLL(str(lib)).raster
            raster.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p,
                               ctypes.c_int, ctypes.c_float] + [ctypes.c_void_p] * 7
            raster.restype = None
            for x0, y0 in [(0, 0), (length - extent, width - extent)]:
                uv = np.ascontiguousarray(triangle[:, :2] / size * extent + [x0, y0], np.float32)
                distance = np.full((size, size), np.inf)
                for j in range(80):
                    cy = first + j*across - y0
                    if -radius <= cy <= extent + radius:
                        for i in range(round(x0/pitch)-1, round((x0+extent)/pitch)+2):
                            cx = (i + (j % 2) / 2)*pitch - x0
                            distance = np.minimum(distance, np.hypot(grid_x - cx, grid_y - cy))
                expected = distance < radius
                # Coordinate quantization at the far end is under one micrometre.
                certain = abs(distance - radius) > 1e-6
                for detail in (1., .5, 0.):
                    depth.fill(-np.inf)
                    raster(size, size, pixels.ctypes.data, depth.ctypes.data, 1, detail,
                           triangle.ctypes.data, color.ctypes.data, uv.ctypes.data,
                           material.ctypes.data, None, None, stock.ctypes.data)
                    holes = ~np.isfinite(depth)
                    self.assertFalse((holes & ~expected & certain).any())
                    if detail == 1:
                        np.testing.assert_array_equal(holes[certain], expected[certain])
                    elif detail == 0:
                        self.assertFalse(holes.any())
                    else:
                        self.assertAlmostEqual(holes.sum() / expected.sum(), .5, delta=.01)


if __name__ == '__main__':
    unittest.main()
