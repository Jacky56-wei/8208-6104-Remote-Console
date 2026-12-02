# -*- coding: utf-8 -*-
"""2026-12-02 實機 Test ID 3：下電 case 每個 rail 都判「低於設計 min」——穩態取了關電後的 0 V。
下電改取關電（高門檻往下穿越）之前；窗口內沒有關電前的穩態 → None（N/A），不判 FAIL。"""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scope_wave_saver import speccmp as SC  # noqa: E402


def fall(t_off=0.0, v=1.8):
    t = np.linspace(-0.035, 0.015, 5001)
    y = np.where(t < t_off, v, 0.0) + np.random.default_rng(0).normal(0, 0.002, t.size)
    return t, y


class SteadyDown(unittest.TestCase):
    def test_up_unchanged(self):
        t, y = fall()
        y = 1.8 - y                                   # 上電：0 → 1.8
        self.assertAlmostEqual(SC.steady_mean(t, y, t_on=0.001), 1.8, places=2)

    def test_down_uses_before_t_on(self):
        t, y = fall(t_off=-0.005)
        self.assertLess(SC.steady_mean(t, y, t_on=-0.005), 0.05)               # 舊行為：關電後的 0 V
        self.assertAlmostEqual(SC.steady_mean(t, y, t_on=-0.005, down=True), 1.8, places=2)

    def test_down_no_cross_uses_head(self):
        t, y = fall(t_off=1.0)                        # 整個窗口都還沒關
        self.assertAlmostEqual(SC.steady_mean(t, y, down=True, nom=1.8), 1.8, places=2)

    def test_down_already_off_is_none(self):
        t, y = fall(t_off=-1.0)                       # 窗口開始前就關了 → 沒有關電前的穩態
        self.assertIsNone(SC.steady_mean(t, y, down=True, nom=3.3))

    def test_current_peak(self):
        t, y = fall()
        self.assertAlmostEqual(SC.steady_mean(t, y, kind="current", down=True), y.max())


if __name__ == "__main__":
    unittest.main()
