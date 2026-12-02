# -*- coding: utf-8 -*-
"""自訂 ARB（arbtpl CUSTOM，不限 Test ID）＋ 簡化版擷取輸出 ＋ ⤒ 套用觸發指令。

2026-12-02 使用者：「做一個 6705 ARB 設定頁面 不局限 test id」「控制 ARB 加兩台示波器波形抓取」「多一個自動認碟功能」
離線：SimScope ＋ SimN6705 ＋ 模擬 Linux，不接實機。
"""
from __future__ import annotations

import csv
import glob
import json
import os
import sys
import tempfile
import unittest

os.environ.setdefault("U2_TOOL_DIR", os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool")
_TOOL = os.environ["U2_TOOL_DIR"]
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)
try:
    from u2core import arbmodule as AM
    HAVE_U2 = True
except Exception:  # noqa: BLE001
    HAVE_U2 = False

from scope_wave_saver import arbtpl as T
from scope_wave_saver import settings as ST


def _udef():
    c = AM.ArbConfig(channel=1, shape="UDEF", steps=[[12.0, 0.002, 0], [0.0, 0.005, 0], [12.0, 0.01, 0]],
                     last_value=True, dc_value=12.0, name="my")
    return {"cfg": c.to_dict()}


@unittest.skipUnless(HAVE_U2, "需要 Autotest_tool u2core（U2_TOOL_DIR）")
class CustomTemplateTest(unittest.TestCase):
    def test_build_uses_selected_channel(self):
        c = T.build("CUSTOM", _udef(), ch=3, idx=0)
        self.assertEqual((c.shape, c.channel), ("UDEF", 3))
        self.assertEqual(T.n_sweep("CUSTOM", _udef()), 1)
        self.assertAlmostEqual(AM.duration(c), 0.017, places=6)
        self.assertEqual(AM.validate(c)[0], [])
        self.assertAlmostEqual(T.vmax("CUSTOM", _udef()), 12.0)

    def test_all_shapes_build(self):
        for k, *_r in AM.SHAPES:
            if k in ("NONE", "SEQ", "CDW"):
                continue
            c = AM.ArbConfig(channel=1, shape=k, dc_value=12.0)
            if k == "UDEF":
                c.steps = [[12.0, 0.001, 0], [0.0, 0.001, 0]]
            got = T.build("CUSTOM", {"cfg": c.to_dict()}, ch=3)
            self.assertEqual(got.shape, k)

    def test_continuous_and_none_rejected(self):
        c = AM.ArbConfig(channel=1, shape="STEP", continuous=True)
        with self.assertRaises(ValueError):
            T.build("CUSTOM", {"cfg": c.to_dict()}, ch=3)
        with self.assertRaises(ValueError):
            T.build("CUSTOM", {"cfg": AM.ArbConfig(shape="NONE").to_dict()}, ch=3)
        with self.assertRaises(ValueError):
            T.build("CUSTOM", {}, ch=3)

    def test_describe(self):
        d = T.describe("CUSTOM", _udef(), 0)
        self.assertEqual(d["template"], "CUSTOM")
        self.assertEqual(d["shape"], "User Defined")
        self.assertEqual(d["points"], 3)
        c = AM.ArbConfig(shape="TRAP")
        d = T.describe("CUSTOM", {"cfg": c.to_dict()}, 0)
        self.assertIn("v1=", d["params"])
        self.assertNotIn("points", d)


@unittest.skipUnless(HAVE_U2, "需要 Autotest_tool u2core（U2_TOOL_DIR）")
class CustomCaptureTest(unittest.TestCase):
    def test_custom_arb_capture_with_auto_nvme(self):
        from scope_wave_saver.capture import Capture
        from scope_wave_saver.lecroy import SimBus, SimScope
        from scope_wave_saver.link import Link
        from scope_wave_saver.n6705 import SimN6705
        from scope_wave_saver.nvmehost import DEMO_HOST
        bus = SimBus(seed=2)
        links = {r: Link(m, lambda m=m: SimScope("SIM", m, bus=bus), log=lambda *_: None)
                 for r, m in (("master", "8208HD"), ("slave", "6104B"))}
        psu = Link("N6705", lambda: SimN6705("SIM", bus=bus), log=lambda *_: None)
        for ln in list(links.values()) + [psu]:
            ln.start()
            self.assertTrue(ln.wait_up(timeout=10))
        base = tempfile.mkdtemp()
        chans = {"8208HD": [(8, "RSTn")], "6104B": [(1, "VIN")]}
        cfg = dict(count=2, trig_timeout_s=0, base=base, prefix="c", chans=chans,
                   fmt={"png": True, "trc": False, "csv": True, "npz": False}, legend="",
                   trig={"src": "C8", "level": 0.9, "slope": "NEG"}, trig_text="",
                   nvme={"on": True, "sim": True, "host": DEMO_HOST, "auto": True, "settle_s": "0.1", "timeout_s": "3",
                         "retries": "0", "wait_s": 0.1},
                   force_on_miss=True, autoscale_on_miss=False, autoscale={},
                   arb={"chans": [{"ch": 3, "label": "VIN", "tpl": "CUSTOM", "p": _udef(), "keep_v": 12.0}],
                        "sweep_mode": "each", "nsweep": 1, "end": "off"})
        logs = []
        cap = Capture(links, cfg, log=logs.append, psu=psu)
        cap.start()
        cap.th.join(timeout=120)
        for ln in list(links.values()) + [psu]:
            ln.close()
        self.assertFalse(cap.running)
        with open(os.path.join(cap.run_dir, "summary.csv"), encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 2, logs[-8:])
        head = list(rows[0].keys())
        # 簡化版：沒有時序／規格／突波雜訊／P 量測欄
        for gone in ("時序判定", "順序", "規格總判定"):
            self.assertNotIn(gone, head)
        self.assertEqual(rows[0]["ARB 範本"], "自訂 ARB（N6705 全形狀）")
        self.assertEqual(rows[0]["NVMe 判定"], "OK")
        # 每次只存波形：上下實圖、兩台實圖、CSV、info.json；沒有時序／突波檔
        files = [os.path.basename(p) for p in glob.glob(os.path.join(cap.run_dir, "0001_*", "*"))]
        self.assertIn("0001_畫面_上下.png", files)
        self.assertIn("0001_輔_6104B_C1_VIN.csv", files)
        self.assertFalse(any("時序" in x or "突波" in x or "pmeas" in x for x in files), files)
        info = json.load(open(glob.glob(os.path.join(cap.run_dir, "0001_*", "0001_info.json"))[0], encoding="utf-8"))
        self.assertEqual(info["arb"]["channels"][0]["shape"], "UDEF")
        self.assertEqual(info["nvme"]["result"], "OK")
        # 各 rail Rise／Fall／Δt 整理表
        self.assertTrue(os.path.isfile(os.path.join(cap.run_dir, "rail_時序整理.csv")))
        # 結束自動匯出 HTML（All in Test 同版面：u2core.htmlreport.write_summary；不放每一次擷取）
        rep = os.path.join(cap.run_dir, "報告.html")
        self.assertTrue(os.path.isfile(rep), logs[-5:])
        doc = open(rep, encoding="utf-8").read()
        for want in ("data-allintest-layout", "報告表頭", "陪測儀器", "中控電腦", "Rail 時序整理", "自動認碟", "N6705"):
            self.assertIn(want, doc)
        # 每次擷取（ARB case）一段：實圖＋這個 case 的 ARB 波形＋各通道波形（12-02 使用者後來要求放進來）
        self.assertEqual(doc.count("<details class='case'"), 2)
        self.assertEqual(doc.count("<figure class='shot'"), 2 * 3)
        self.assertIn("ARB 波形（這個 case）", doc)
        self.assertIn("各通道波形（PC 繪圖）", doc)
        for seq_dir in glob.glob(os.path.join(cap.run_dir, "000[12]_*")):
            pre = os.path.basename(seq_dir)[:5]
            self.assertTrue(os.path.isfile(os.path.join(seq_dir, pre + "ARB波形.png")))
            self.assertTrue(os.path.isfile(os.path.join(seq_dir, pre + "波形.png")))
        self.assertTrue(os.path.isfile(os.path.join(cap.run_dir, "run_info.json")))


class WriteTriggerTest(unittest.TestCase):
    def _run(self, role):
        sent = []
        q = lambda c: "C8:TRIG_SLOPE NEG" if "SLOPE" in c else "TriggerOut"  # noqa: E731
        bad = ST.write_trigger(sent.append, q, role, {"src": "C8", "level": 0.9, "slope": "NEG"},
                               {"tdiv": 0.001, "delay": -0.003})
        return sent, bad

    def test_master(self):
        sent, _bad = self._run("master")
        self.assertIn("TIME_DIV 0.001", sent)
        self.assertIn("TRIG_DELAY -0.003", sent)
        self.assertIn("TRIG_SELECT EDGE,SR,C8,HT,OFF", sent)
        self.assertIn("C8:TRIG_LEVEL 0.9", sent)
        # 不動通道 V/div、P1–P24
        self.assertFalse(any("VOLT_DIV" in c or "app.Measure" in c for c in sent), sent)

    def test_slave_only_sync(self):
        sent, _bad = self._run("slave")
        self.assertFalse(any(c.startswith("C8:") for c in sent))
        self.assertTrue(any("EX10" in c for c in sent), sent)


if __name__ == "__main__":
    unittest.main()
