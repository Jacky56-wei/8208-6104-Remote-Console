# -*- coding: utf-8 -*-
"""2026-12-04 使用者：「主 ch8 改 VIN 當 trigger，slave ch1 改為 RSTn」
→ 主 C8 = VIN（主觸發）、輔 C1 = RSTn；VIN 觸發準位跟 ARB 最高電壓走（PJ2 M.2 3.3 V → 1.65 V）。"""
from __future__ import annotations

import os
import tkinter as tk
import unittest

import numpy as np

from scope_wave_saver import lecroy as L
from scope_wave_saver import rails as R


class WiringTest(unittest.TestCase):
    def test_names(self):
        self.assertEqual(R.NAMES["8208HD"][7], "VIN")
        self.assertEqual(R.NAMES["6104B"][0], "RSTn")
        self.assertEqual(R.find("VIN"), ("8208HD", 8))
        self.assertEqual(R.find("RSTn"), ("6104B", 1))
        self.assertEqual(R.find("XYZ"), (None, None))

    def test_sim_vin_trigger_3v3(self):
        """模擬：ARB 0 → 3.3 V 斜坡；主觸發 C8 VIN 1.65 V ↑ → 觸發點就在 VIN 過 1.65 V；波形照接線放"""
        tp = np.array([0.0, 1e-3, 6e-3, 10e-3])
        vp = np.array([0.0, 0.0, 3.3, 3.3])
        out, t_trig = L.sim_arb_waves(tp, vp, rng=np.random.default_rng(0), trig={"src": "C8", "level": 1.65, "slope": "POS"})
        self.assertIsNotNone(t_trig)
        self.assertAlmostEqual(t_trig, 1e-3 + 2.5e-3, delta=5e-5)          # 1.65 / 3.3 × 5 ms
        t, vin = out["8208HD"][8]
        self.assertAlmostEqual(float(np.interp(0.0, t, vin)), 1.65, delta=0.02)   # t = 0 就是觸發點
        self.assertGreater(float(np.max(vin)), 3.2)
        _t, vbus = out["6104B"][2]
        self.assertGreater(float(np.max(vbus)), 3.2)

    def test_sim_default_level_follows_arb(self):
        """沒給準位：VIN 觸發準位 = ARB 最高電壓 50 %（不是 12 V 的 6 V，否則 3.3 V 永遠不觸發）"""
        tp = np.array([0.0, 1e-3, 6e-3, 10e-3])
        vp = np.array([0.0, 0.0, 3.3, 3.3])
        _out, t_trig = L.sim_arb_waves(tp, vp, trig={"src": "C8", "slope": "POS"})
        self.assertIsNotNone(t_trig)


@unittest.skipUnless(os.environ.get("DISPLAY"), "需要 DISPLAY")
class GuiTrigLevelTest(unittest.TestCase):
    def setUp(self):
        from scope_wave_saver import gui as G
        self.G = G
        self.app = G.WaveSaverUI(demo=True, settings="-")
        self.app.withdraw()

    def tearDown(self):
        try:
            self.app.destroy()
        except tk.TclError:
            pass

    def test_default_trigger_is_c8_vin(self):
        self.assertEqual(self.app.v["trig_src"].get().split(), ["C8", "VIN"])

    def test_level_follows_vin(self):
        a = self.app
        a._pick_tpl("SV3")
        # VIN 標稱改 3.3（PJ2 M.2）→ 準位 0.9（舊 RSTn 設定）不在 5–95 % 內？0.9 在 → 保留；12 V 的 6 V 不在 → 改 1.65
        a.v["trig_level"].set("6")
        self._set_vin("3.3")
        a._sync_trig_level()
        self.assertAlmostEqual(float(a.v["trig_level"].get()), 1.65, places=3)
        a.v["trig_level"].set("1.2")
        a._sync_trig_level()
        self.assertAlmostEqual(float(a.v["trig_level"].get()), 1.2, places=3)   # 合理的手動值不動

    def test_autoscale_vin_follows_arb(self):
        """強制擷取後 Auto scale：VIN 3.3 V → 範圍 3.3 V（不是 12 V 標稱）"""
        a = self.app
        a._pick_tpl("SV3")
        self._set_vin("3.3")
        plan = a._autoscale_plan()
        ch = R.find("VIN")[1]
        row = next(x for x in plan["8208HD"] if x["ch"] == ch)
        self.assertAlmostEqual(row["vmax"], 3.3, places=3)

    def _set_vin(self, v):
        self.app.v["arb_SV3_vin"].set(v)


if __name__ == "__main__":
    unittest.main()
