# -*- coding: utf-8 -*-
"""V/div、Offset 讀回 / 寫入（settings.read_vdiv / write_vdiv）＋ Auto scale 後自動讀回。

2026-11-29 使用者：「Auto scale 調出來的 V/div 弄一個讀回儀器設定跟寫入儀器」
離線：SimScope（記住寫入的 V/div、Offset，可讀回），不接實機。
"""
from __future__ import annotations

import os
import sys
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import settings as ST
from scope_wave_saver.lecroy import SimBus, SimScope

try:
    from u2core.scopescale import auto_scale_channels, best_vdiv
    HAVE_U2 = True
except Exception:  # noqa: BLE001
    HAVE_U2 = False


def _scope(model="6104B"):
    s = SimScope("SIM", model, bus=SimBus(seed=1))
    s.open()
    return s


class VdivRwTest(unittest.TestCase):
    def test_write_then_read(self):
        s = _scope()
        rows = [{"ch": 1, "vdiv": 2.0, "offset": -6.0}, {"ch": 2, "vdiv": 0.5, "offset": None},
                {"ch": 3, "vdiv": None, "offset": None}, {"ch": 4, "vdiv": 0.2, "offset": -0.6}]
        bad = ST.write_vdiv(s.w, s.q, "6104B", rows, units={4: "A"})
        self.assertEqual(bad, [])
        self.assertIn("C1:VOLT_DIV 2V", s.sent)
        self.assertIn("VBS 'app.Acquisition.C4.VerScale = 0.2'", s.sent)     # 電流通道走 VBS
        self.assertFalse(any(x.startswith("C3:") for x in s.sent))          # 空白 = 不送
        got = {r["ch"]: r for r in ST.read_vdiv(s.q, "6104B", {4: "A"})}
        self.assertEqual((got[1]["vdiv"], got[1]["offset"]), (2.0, -6.0))
        self.assertEqual((got[4]["vdiv"], got[4]["offset"]), (0.2, -0.6))
        self.assertEqual(len(got), 4)

    def test_mismatch_reported(self):
        s = _scope()
        q0 = s.q
        s.q = lambda c: "C1:VOLT_DIV 5.0000E-01 V" if c.upper() == "C1:VOLT_DIV?" else q0(c)   # 示波器沒吃進去
        bad = ST.write_vdiv(s.w, s.q, "6104B", [{"ch": 1, "vdiv": 2.0, "offset": None}])
        self.assertEqual(len(bad), 1)
        self.assertIn("C1 V/div 寫 2", bad[0])

    @unittest.skipUnless(HAVE_U2, "需要 Autotest_tool u2core（U2_TOOL_DIR）")
    def test_autoscale_result_readback(self):
        s = _scope("8208HD")
        auto_scale_channels(s.w, s.q, [{"ch": 1, "vmax": 0.84}, {"ch": 8, "vmax": 3.3}], verify=False)
        got = {r["ch"]: r for r in ST.read_vdiv(s.q, "8208HD")}
        self.assertEqual(got[1]["vdiv"], best_vdiv(0.84)[0])
        self.assertEqual(got[8]["offset"], best_vdiv(3.3)[1])
        self.assertEqual(len(got), 8)


if __name__ == "__main__":
    unittest.main()
