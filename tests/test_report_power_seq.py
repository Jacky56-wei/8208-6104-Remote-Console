# -*- coding: utf-8 -*-
"""2026-12-04 使用者貼人工報告（Power Sequence）→「改為上下圖合在一起」：
Test ID 3 報告加 Power Sequence 總表：每個 t1 一列，Power On（Ramp up）／Power Off（Ramp down）各放兩台合成實圖。"""
from __future__ import annotations

import os
import re
import sys
import tempfile
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)
try:
    import u2core.htmlreport  # noqa: F401
    HAVE_U2 = True
except Exception:  # noqa: BLE001
    HAVE_U2 = False


@unittest.skipUnless(HAVE_U2, "需要 Autotest_tool u2core（U2_TOOL_DIR）")
class PowerSeqReportTest(unittest.TestCase):
    def test_power_sequence_table(self):
        from scope_wave_saver.capture import Capture
        from scope_wave_saver.lecroy import SimBus, SimScope
        from scope_wave_saver.link import Link
        from scope_wave_saver.n6705 import SimN6705
        bus = SimBus(seed=3)
        links = {r: Link(m, lambda m=m: SimScope("SIM", m, bus=bus), log=lambda *_: None)
                 for r, m in (("master", "8208HD"), ("slave", "6104B"))}
        psu = Link("N6705", lambda: SimN6705("SIM", bus=bus), log=lambda *_: None)
        for ln in list(links.values()) + [psu]:
            ln.start()
            assert ln.wait_up(timeout=10)
        p = {"vin": "3.3", "t1": "1.65/3.3", "dir": "上+下"}
        cfg = dict(count=4, trig_timeout_s=0, base=tempfile.mkdtemp(), prefix="ps",
                   chans={"8208HD": [(8, "RSTn")], "6104B": [(1, "VIN")]},
                   fmt={"png": True, "trc": False, "csv": False, "npz": False}, legend="",
                   trig={"src": "C8", "level": 0.9, "slope": "EITHER"}, trig_text="",
                   force_on_miss=True, autoscale_on_miss=False, autoscale={}, html=True,
                   arb={"chans": [{"ch": 3, "label": "CH3", "tpl": "SV3", "p": p}], "sweep_mode": "each",
                        "nsweep": 4, "cases": [], "end": "off", "off_s": 0.1})
        logs = []
        cap = Capture(links, cfg, log=logs.append, psu=psu)
        cap.start()
        cap.th.join(timeout=240)
        for ln in list(links.values()) + [psu]:
            ln.close()
        self.assertEqual(cap.done, 4, "\n".join(logs[-8:]))
        html = open(os.path.join(cap.run_dir, "報告.html"), encoding="utf-8").read()
        self.assertIn("<h2>Power Sequence · Test ID 3 · Voltage ramp（VIN 3.3 V）</h2>", html)
        i = html.index("<h2>Power Sequence")
        seg = html[i:i + 4000000]
        self.assertIn("Power On（Ramp up）", seg)
        self.assertIn("<td>1.65 ms</td>", seg)
        self.assertIn("<td>3.3 ms</td>", seg)
        row = seg[seg.index("<td>1.65 ms</td>"):seg.index("<td>3.3 ms</td>")]
        self.assertEqual(len(re.findall(r"<img style='width:100%' src='data:image/png;base64,", row)), 2)   # Power On＋Power Off
        self.assertIn("C8　<b>RSTn</b>", seg)

    def test_no_image_no_section(self):
        from scope_wave_saver import report as RP
        self.assertEqual(RP._power_seq(tempfile.mkdtemp(), [{"seq": 1, "arb": {"channels": [{"case_label": "Falling 12 → 0"}]}}],
                                       [], lambda r, n: "", {}, lambda p: p), "")

    def test_other_test_id_rows_per_case(self):
        """12-04「這個 UI 內 Test ID report 都改這樣子…但 test case 要變動」：Test ID 11 → 每個 case 一列"""
        from scope_wave_saver import report as RP
        d = tempfile.mkdtemp()
        caps = []
        for seq, (no, lab) in enumerate(((1, "t 10 ms"), (2, "t 20 ms"), (1, "t 10 ms")), start=1):
            f = os.path.join(d, f"{seq:04d}_x")
            os.makedirs(f)
            open(os.path.join(f, f"{seq:04d}_畫面_上下.png"), "wb").write(b"png")
            caps.append({"seq": seq, "nvme": {"result": "OK"},
                         "arb": {"channels": [{"case": no, "case_label": lab, "template_name": "Test ID 11 · Instant ON/OFF"}]}})
        h = RP._power_seq(d, caps, [], lambda r, n: "", {}, lambda p: "IMG")
        self.assertIn("<h2>Power Sequence · Test ID 11 · Instant ON/OFF</h2>", h)
        self.assertIn("<th>Test case</th>", h)
        self.assertEqual(h.count("<tr><td>Case 1 t 10 ms</td>"), 1)              # 重複跑的同一 case 疊在同一列
        self.assertEqual(h.count("<tr><td>Case 2 t 20 ms</td>"), 1)
        self.assertEqual(h.count("src='IMG'"), 3)


if __name__ == "__main__":
    unittest.main()
