# -*- coding: utf-8 -*-
"""波形檢視的自動觀察區（2026-12-02 使用者：「把整個 waveform 放至整個頁面，正確觀察區域（auto scale）」）"""
from __future__ import annotations

import unittest

import numpy as np

from scope_wave_saver import waveview as WV


class ObserveTest(unittest.TestCase):
    def test_change_span_and_window(self):
        t = np.linspace(-10e-3, 10e-3, 20001)
        rng = np.random.default_rng(0)
        a = np.where(t > -2e-3, 12.0, 0.0) + rng.normal(0, 0.02, len(t))     # -2 ms 上電
        b = np.clip((t - 1e-3) / 1e-3, 0, 1) * 1.8 + rng.normal(0, 0.005, len(t))   # 1 → 2 ms ramp
        flat = np.full_like(t, 3.3) + rng.normal(0, 0.01, len(t))           # 沒變化
        s = WV.change_span(t, a)
        self.assertAlmostEqual(s[0], -2e-3, delta=0.1e-3)
        self.assertIsNone(WV.change_span(t, flat))
        w0, w1 = WV.observe_window({1: (t, a), 2: (t, b), 3: (t, flat)})
        self.assertLess(w0, -2e-3)
        self.assertGreater(w1, 2e-3)
        self.assertGreater(w0, -4e-3)                                       # 不是整段（-10 ms）
        self.assertLess(w1, 4e-3)
        self.assertEqual(WV.observe_window({3: (t, flat)}), (t[0], t[-1]))  # 都沒變化 → 整段

    def test_decimate_keeps_spikes(self):
        t = np.linspace(0, 1, 100000)
        y = np.zeros_like(t)
        y[54321] = 5.0
        tt, yy = WV.decimate(t, y, 2000)
        self.assertLessEqual(len(tt), 2002)
        self.assertEqual(yy.max(), 5.0)


if __name__ == "__main__":
    unittest.main()
