# -*- coding: utf-8 -*-
"""12-04 實機：rail 平均（steady_mean）用 np.convolve，1–2 M 點、視窗 1 % → 一個 case 算好幾分鐘。
改累加和 O(N)：結果要跟 convolve 一樣，而且 2 M 點 × 12 通道要在幾秒內算完。"""
from __future__ import annotations

import time
import unittest

import numpy as np

from scope_wave_saver import rails as R
from scope_wave_saver import sequencing as SQ


class MovAvgTest(unittest.TestCase):
    def test_same_as_convolve(self):
        rng = np.random.default_rng(1)
        y = rng.normal(0, 1, 5000)
        for n in (1, 2, 5, 37, 500):
            ref = np.convolve(y, np.ones(n) / n, mode="valid")
            np.testing.assert_allclose(SQ.movavg_valid(y, n), ref, atol=1e-9)
        np.testing.assert_allclose(SQ._smooth(y, 9),
                                   np.convolve(np.pad(y, (4, 4), mode="edge"), np.ones(9) / 9, mode="valid"), atol=1e-9)

    def test_full_size_analyze_is_fast(self):
        rng = np.random.default_rng(0)
        waves = {}
        for m, n in (("8208HD", 1_000_000), ("6104B", 2_000_000)):
            t = np.linspace(-1, 1, n)
            for i, nm in enumerate(R.NAMES[m]):
                v = R.VNOM.get(nm, 1.0) or 0.1
                y = v * np.clip((t + 0.5) / 0.01, 0, 1) + rng.normal(0, 0.005, n)
                waves[(m, i + 1)] = (t, y)
        t0 = time.time()
        rows = SQ.analyze(waves, None, ref="VIN", direction="auto")
        dt = time.time() - t0
        self.assertLess(dt, 8.0, f"analyze 花了 {dt:.1f} s")       # 改之前約 40 s（這台）／實機好幾分鐘
        core = next(r for r in rows if r["name"] == "CORE")
        self.assertIsNotNone(core.get("t_on"))


if __name__ == "__main__":
    unittest.main()
