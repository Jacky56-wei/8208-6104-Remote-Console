# -*- coding: utf-8 -*-
"""狀態列燈條：N6705 各通道輸出狀態（n6705.output_states）＋ 觸發燈條流動時機。

2026-11-29 使用者：「Trigger 中 可以UI 秀bar lighting 流水燈」「6705 輸出時也要有bar lighting indicator」
"""
from __future__ import annotations

import unittest

from scope_wave_saver import n6705 as N


class LightbarTest(unittest.TestCase):
    def test_output_states(self):
        d = N.SimN6705("SIM")
        d.open()
        self.assertEqual(N.output_states(d), {1: False, 2: False, 3: False, 4: False})
        d.w("OUTP ON,(@3)")
        self.assertEqual(N.output_states(d)[3], True)
        self.assertEqual([c for c, v in N.output_states(d).items() if v], [3])
        d.w("OUTP OFF,(@3)")
        self.assertFalse(any(N.output_states(d).values()))

    def test_reply_formats(self):
        class Fake:
            def __init__(self, r):
                self.r = r

            def q(self, _c):
                return self.r
        for r, want in (("1", True), ("+1", True), ("ON", True), ("0", False), ("1,0,0,0", True), ("OFF", False)):
            self.assertEqual(N.output_states(Fake(r), (1,))[1], want, r)

    def test_trig_run_states(self):
        try:
            from scope_wave_saver.gui import WaveSaverUI
        except Exception as e:  # noqa: BLE001
            self.skipTest(f"GUI 模組載入失敗：{e}")
        self.assertEqual(set(WaveSaverUI.TRIG_RUN_STATES), {"waiting", "arb"})


if __name__ == "__main__":
    unittest.main()
