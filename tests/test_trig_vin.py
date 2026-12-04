# -*- coding: utf-8 -*-
"""主觸發接線（2026-12-04）：上午改成主 C8 = VIN、輔 C1 = RSTn；中午使用者「主 CH8 改回 RSTN；Slave ch1 改回 VIN」
→ 主 C8 = RSTn（主觸發，準位 0.9 V）、輔 C1 = VIN。觸發改到 VIN／VBUS 時準位跟 ARB 最高電壓走（功能保留）。"""
from __future__ import annotations

import json
import os
import tempfile
import tkinter as tk
import unittest

import numpy as np

from scope_wave_saver import lecroy as L
from scope_wave_saver import rails as R


class WiringTest(unittest.TestCase):
    def test_names(self):
        self.assertEqual(R.NAMES["8208HD"][7], "RSTn")
        self.assertEqual(R.NAMES["6104B"][0], "VIN")
        self.assertEqual(R.find("RSTn"), ("8208HD", 8))
        self.assertEqual(R.find("VIN"), ("6104B", 1))
        self.assertEqual(R.find("XYZ"), (None, None))
        self.assertEqual(R.TRIG_NAME, "RSTn")

    def test_sim_rstn_trigger_3v3_ramp(self):
        """模擬：ARB 0 → 12 V 斜坡；主觸發 C8 RSTn 0.9 V ↑；輔 C1 是 VIN"""
        tp = np.array([0.0, 1e-3, 6e-3, 20e-3])
        vp = np.array([0.0, 0.0, 12.0, 12.0])
        out, t_trig = L.sim_arb_waves(tp, vp, rng=np.random.default_rng(0), trig={"src": "C8", "level": 0.9, "slope": "POS"})
        self.assertIsNotNone(t_trig)
        _t, vin = out["6104B"][1]
        self.assertGreater(float(np.max(vin)), 11.5)
        t, rst = out["8208HD"][8]
        self.assertGreater(float(np.max(rst)), 1.7)


@unittest.skipUnless(os.environ.get("DISPLAY"), "需要 DISPLAY")
class GuiTrigTest(unittest.TestCase):
    def _app(self, settings="-"):
        from scope_wave_saver import gui as G
        a = G.WaveSaverUI(demo=True, settings=settings)
        a.withdraw()
        self.addCleanup(lambda: a.destroy())
        return a

    def test_default_trigger_is_c8_rstn(self):
        a = self._app()
        self.assertEqual(a.v["trig_src"].get().split(), ["C8", "RSTn"])
        self.assertAlmostEqual(float(a.v["trig_level"].get()), 0.9, places=3)

    def test_old_vin_setting_migrates(self):
        """上午存的「C8  VIN 1.65 V」→ 讀回變「C8  RSTn」、準位 0.9 V"""
        p = os.path.join(tempfile.mkdtemp(), "s.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"trig_src": "C8  VIN", "trig_level": "1.65"}, f)
        a = self._app(p)
        self.assertEqual(a.v["trig_src"].get().split(), ["C8", "RSTn"])
        self.assertAlmostEqual(float(a.v["trig_level"].get()), 0.9, places=3)

    def test_rstn_level_not_touched_by_vin(self):
        a = self._app()
        a._pick_tpl("SV3")
        a.v["arb_SV3_vin"].set("3.3")
        a.v["trig_level"].set("0.9")
        a._sync_trig_level()
        self.assertAlmostEqual(float(a.v["trig_level"].get()), 0.9, places=3)

    def test_autoscale_vin_follows_arb(self):
        """強制擷取後 Auto scale：VIN 3.3 V → 範圍 3.3 V（不是 12 V 標稱）"""
        a = self._app()
        a._pick_tpl("SV3")
        a.v["arb_SV3_vin"].set("3.3")
        plan = a._autoscale_plan()
        m, ch = R.find("VIN")
        row = next(x for x in plan[m] if x["ch"] == ch)
        self.assertAlmostEqual(row["vmax"], 3.3, places=3)


if __name__ == "__main__":
    unittest.main()
