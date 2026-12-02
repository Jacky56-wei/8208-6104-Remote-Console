# -*- coding: utf-8 -*-
"""PJ2 設計對照（2026-12-03 使用者：「把 PJ2 each Vol mean／rail-rail 時序／SS time 帶入 UI 說明（用圖片表示）」）"""
from __future__ import annotations

import os
import tempfile
import unittest

import numpy as np

from scope_wave_saver import tooldir

tooldir.setup()


class DesignRefTest(unittest.TestCase):
    def test_design_values_from_autotest(self):
        from scope_wave_saver import designref as D
        r = D.load()
        self.assertFalse(r["fallback"])                                  # 讀得到 Autotest_tool（單一來源）
        self.assertEqual(r["volt"]["CORE"][0], 0.78)
        self.assertEqual(r["volt"]["VIN"][1:], (3.135, 3.465))
        self.assertEqual(r["start"]["CORE"], 0.0)                        # 以 CORE 開始為 0
        self.assertAlmostEqual(r["start"]["DDRVPP"], 1.25)               # RT5147 POR 2.0 − 0.75
        self.assertAlmostEqual(r["start"]["NFCORE"], 2.5)
        self.assertAlmostEqual(r["start"]["NFIO"], 3.0)                  # NFCORE PG（2.75）＋ TPS 0.25
        self.assertAlmostEqual(r["rst"], 8.25)                           # CORE POK 0.25 ＋ 8 ms
        self.assertEqual(r["ss"]["CORE"], (0.25, 0.40))
        # 跟 Autotest_tool 的 FALLBACK 一致（Autotest 改了要記得同步備用值）
        self.assertEqual(r["volt"]["NFIO"], D.FALLBACK["volt"]["NFIO"])

    def test_compare_rows(self):
        from scope_wave_saver import designref as D
        ref = D.load()
        rows = [{"name": "CORE", "kind": "rail", "direction": "up", "t_lo": 1.0e-3, "rise": 0.2e-3, "v_on": 0.781},
                {"name": "DDRVPP", "kind": "rail", "direction": "up", "t_lo": 2.3e-3, "rise": 0.18e-3, "v_on": 1.9},
                {"name": "RSTn", "kind": "logic", "direction": "up", "t_on": 9.2e-3, "v_on": 1.8}]
        tab = {r[0]: r for r in D.compare_rows(ref, D.measured(rows))}
        self.assertEqual(tab["CORE"][4], "in")
        self.assertEqual(tab["DDRVPP"][4], "out")                        # 1.9 > 1.827
        self.assertEqual(tab["CORE"][6], "0.00")
        # DDRVPP 開始：(2.3 − 0.1×0.225) − (1.0 − 0.1×0.25) ms
        self.assertEqual(tab["DDRVPP"][6], f"{(2.3 - 0.0225) - (1.0 - 0.025):.2f}")
        self.assertEqual(tab["CORE"][8], "0.25")                         # 0.2 ÷ 0.8
        self.assertEqual(tab["RSTn"][5], "8.25")
        self.assertEqual(tab["GPIO"][5], "依 P_SB")

    def test_png(self):
        from scope_wave_saver import designref as D
        from scope_wave_saver import sequencing as SQ
        from scope_wave_saver.lecroy import sim_waves
        d = tempfile.mkdtemp()
        p0 = D.png(os.path.join(d, "a.png"))
        w = {}
        for m in ("8208HD", "6104B"):
            for ch, tw in sim_waves(m, t0=-8e-3, t1=10e-3, rng=np.random.default_rng(1), direction="up").items():
                w[(m, ch)] = tw
        p1 = D.png(os.path.join(d, "b.png"), w, SQ.analyze(w, direction="up"), title="#1", demo=True)
        from PIL import Image
        for p in (p0, p1):
            self.assertEqual(Image.open(p).size, (1600, 900))


if __name__ == "__main__":
    unittest.main()
