# -*- coding: utf-8 -*-
"""12-04 使用者：「示波器 SCALE H/V 請吃 ScopeWaveSaver 最後設定」→ 本工具把最後讀回／Auto scale 的每通道 V/div、Offset
存進 settings.json（scope_vdiv），All in Test tool（u2core.swshv）讀這份；這次還沒讀回 → 保留上次存的。

    U2_TOOL_DIR=<Autotest_tool> xvfb-run -a python -m pytest tests/test_hv_save.py
"""
from __future__ import annotations

import json
import os
import tempfile
import time
import unittest

HAVE_DISPLAY = bool(os.environ.get("DISPLAY")) or os.name == "nt"


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class HvSave(unittest.TestCase):
    def _app(self, st):
        try:
            from scope_wave_saver.gui import WaveSaverUI
        except SystemExit as e:
            self.skipTest(str(e))
        a = WaveSaverUI(demo=True, layout="-", settings=st)
        t = time.time()
        while time.time() - t < 1.0:
            a.update()
            time.sleep(0.02)
        return a

    def test_vdiv_saved_and_kept(self):
        st = os.path.join(tempfile.mkdtemp(), "settings.json")
        a = self._app(st)
        try:
            a.v["tdiv"].set("0.005")
            a.v["tdiv_s"].set("0.01")
            a._on_cap("vdiv", {"model": "8208HD", "rows": [{"ch": 1, "vdiv": 0.2, "offset": -0.6}, {"ch": 8, "vdiv": 0.5, "offset": -1.5}]})
            a._on_cap("vdiv", {"model": "6104B", "rows": [{"ch": 1, "vdiv": 1.0, "offset": -3.0}]})
            d = json.load(open(st, encoding="utf-8"))
            self.assertEqual(d["tdiv"], "0.005")
            self.assertEqual(d["tdiv_s"], "0.01")
            self.assertEqual(d["scope_vdiv"]["8208HD"][1], {"ch": 8, "vdiv": 0.5, "offset": -1.5})
            self.assertEqual(d["scope_vdiv"]["6104B"][0]["vdiv"], 1.0)
            self.assertEqual(d["scope_names"]["8208HD"][7], "RSTn")
            self.assertEqual(d["scope_roles"], {"master": "8208HD", "slave": "6104B"})
            self.assertTrue(d["scope_hv_time"])
        finally:
            a._quit()
        b = self._app(st)                                   # 重開、還沒讀回 → 存檔不能把上次的 V/div 蓋掉
        try:
            b.scope_vhold = {}                              # （示範模式開程式會自動讀回模擬示波器 → 先清掉，模擬「還沒讀回」）
            b.autosave()
            d = json.load(open(st, encoding="utf-8"))
            self.assertEqual(d["scope_vdiv"]["8208HD"][0]["vdiv"], 0.2)
        finally:
            b._quit()


if __name__ == "__main__":
    unittest.main()
