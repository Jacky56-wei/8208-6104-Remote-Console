# -*- coding: utf-8 -*-
"""2026-12-05 使用者：「CH1–CH11 P measurement 示波器要 mean；CH9/10 要有 rise time、delta time」
12 CH 編號：8208HD C1–C8 = CH1–CH8、6104B C1–C4 = CH9–CH12（VIN、VBUS、BUSPG、IBUS）。"""
from __future__ import annotations

import csv
import json
import os
import sys
import tempfile
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

from scope_wave_saver import pmeas as PM  # noqa: E402


class FixedRowsTest(unittest.TestCase):
    def test_master_mean_c1_c8(self):
        sl = PM.parse(PM.fixed_rows("8208HD"), "8208HD", 8)
        self.assertEqual([(s["p"], s["param"], s["ch1"]) for s in sl], [(i, "MEAN", i) for i in range(1, 9)])
        self.assertTrue(all(s["where"] == "scope" for s in sl))

    def test_slave_mean_rise_dt(self):
        sl = PM.parse(PM.fixed_rows("6104B"), "6104B", 4)
        got = [(s["p"], s["param"], s["ch1"], s["ch2"]) for s in sl]
        self.assertEqual(got, [(1, "MEAN", 1, None), (2, "MEAN", 2, None), (3, "MEAN", 3, None),   # CH9–CH11
                               (4, "RISE", 1, None), (5, "RISE", 2, None),                         # CH9 VIN、CH10 VBUS
                               (6, "DTLEV", 1, 2)])                                                # Δt CH9 → CH10
        self.assertTrue(all(s["where"] == "scope" for s in sl))            # 6104B 上限 P1–P8，都在示波器量
        self.assertEqual((sl[5]["lv1"], sl[5]["lv2"]), (90.0, 90.0))
        self.assertNotIn(4, [s["ch1"] for s in sl])                        # CH12 IBUS 不量

    def test_cmds(self):
        sl = PM.parse(PM.fixed_rows("6104B"), "6104B", 4)
        cmds = PM.setup_cmds(sl, PM.inst_max("6104B"))
        self.assertIn("VBS 'app.Measure.StatsOn = True'", cmds)
        self.assertIn('VBS \'app.Measure.P4.ParamEngine = "Rise"\'', cmds)
        self.assertIn('VBS \'app.Measure.P6.ParamEngine = "DeltaTimeAtLevel"\'', cmds)
        self.assertIn('VBS \'app.Measure.P6.Source2 = "C2"\'', cmds)
        self.assertIn("VBS 'app.Measure.P7.View = False'", cmds)


class CaptureWritesTest(unittest.TestCase):
    def test_capture_sends_and_saves(self):
        from scope_wave_saver.capture import Capture
        from scope_wave_saver.lecroy import SimBus, SimScope
        from scope_wave_saver.link import Link
        from scope_wave_saver.rails import NAMES
        bus = SimBus(seed=5)
        links = {r: Link(m, lambda m=m: SimScope("SIM", m, bus=bus), log=lambda *_: None)
                 for r, m in (("master", "8208HD"), ("slave", "6104B"))}
        for ln in links.values():
            ln.start()
            assert ln.wait_up(timeout=10)
        cfg = dict(count=1, trig_timeout_s=10, base=tempfile.mkdtemp(), prefix="pm",
                   chans={m: [(i + 1, n) for i, n in enumerate(NAMES[m])] for m in NAMES},
                   fmt={"png": True, "trc": False, "csv": False, "npz": False}, legend="",
                   trig={"src": "C8", "level": 0.9, "slope": "POS"}, trig_text="", html=False)
        logs = []
        cap = Capture(links, cfg, log=logs.append)
        cap.start()
        cap.th.join(timeout=120)
        sent = {m: list(links[r].dev.sent) for r, m in (("master", "8208HD"), ("slave", "6104B"))}
        for ln in links.values():
            ln.close()
        self.assertEqual(cap.done, 1, "\n".join(logs[-8:]))
        self.assertIn('VBS \'app.Measure.P8.Source1 = "C8"\'', sent["8208HD"])
        self.assertIn('VBS \'app.Measure.P6.ParamEngine = "DeltaTimeAtLevel"\'', sent["6104B"])
        rows = list(csv.DictReader(open(os.path.join(cap.run_dir, "P量測整理.csv"), encoding="utf-8-sig")))
        self.assertEqual(len(rows), 8 + 6)
        self.assertEqual(sorted(r["CH"] for r in rows if r["參數"] == "MEAN"),
                         sorted(f"CH{i}" for i in range(1, 12)))
        rise = {r["訊號"]: r for r in rows if r["參數"] == "RISE"}
        self.assertEqual(set(rise), {"VIN", "VBUS"})
        dt = [r for r in rows if r["參數"] == "DELTA_TIME"]
        self.assertEqual([(r["CH"], r["訊號"]) for r in dt], [("CH9→CH10", "VIN → VBUS")])
        info = [f for f in os.listdir(cap.run_dir) if f.startswith("0001_")]
        j = json.load(open(os.path.join(cap.run_dir, info[0], "0001_info.json"), encoding="utf-8"))
        self.assertEqual(len(j["pmeas"]), 14)
        self.assertTrue(any("P 量測：" in x for x in logs))
        # 12-05「抓波形是以上 P 都要顯示一起抓」：每次 arm 前補 ShowMeasure；波形圖標上 P 值
        for m, ss in sent.items():
            i_show = max(i for i, x in enumerate(ss) if "ShowMeasure = True" in x)
            i_arm = max(i for i, x in enumerate(ss) if x.upper().startswith(("TRIG_MODE SINGLE", "TRMD SINGLE")))
            self.assertLess(i_show, i_arm, m)
        lab = Capture._pm_labels(j["pmeas"])
        self.assertEqual(len(lab[("8208HD", 1)]), 1)
        self.assertTrue(lab[("8208HD", 1)][0].startswith("P1 Mean "))
        self.assertEqual([x.split()[1] for x in lab[("6104B", 1)]], ["Mean", "Rise", "Δt→VBUS"])
        self.assertEqual([x.split()[1] for x in lab[("6104B", 2)]], ["Mean", "Rise"])
        self.assertTrue(os.path.getsize(os.path.join(cap.run_dir, info[0], "0001_波形.png")) > 1000)


if __name__ == "__main__":
    unittest.main()
