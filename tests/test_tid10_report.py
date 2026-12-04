# -*- coding: utf-8 -*-
"""2026-12-04 使用者人工報告（Test ID 10）→「照這樣方式做」「波形就要以 master＋slave 一起」「BUSPG OK」：
- 每個 margin 都是 0 V → 該電壓冷開機（Power On），觸發 RSTn ↑
- 主＋輔所有通道疊同一張 <序號>_波形_合併.png；info.json 存各通道最後 25 % 平均
- 報告：Test Result 表（一欄一個 %、各訊號平均、每次認碟、PLP（BUSPG））＋ Power On 波形一列三張"""
from __future__ import annotations

import json
import glob
import os
import re
import sys
import tempfile
import unittest

_TOOL = os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool"
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)
try:
    import u2core.arbmodule  # noqa: F401
    HAVE_U2 = True
except Exception:  # noqa: BLE001
    HAVE_U2 = False


@unittest.skipUnless(HAVE_U2, "需要 Autotest_tool u2core（U2_TOOL_DIR）")
class Tid10Test(unittest.TestCase):
    def test_cases_are_cold_power_on(self):
        from scope_wave_saver import arbtpl as T
        from scope_wave_saver.capture import _arb_levels
        p = {"vin": "3.3", "pct": T.FIELDS["SV10"][1][2], "dwell": "3s"}
        self.assertEqual(p["pct"], "90/92.5/95/100/105/107.5/110")
        rows = T.case_rows("SV10", p)
        self.assertEqual(len(rows), 7)
        cfg = T.build("SV10", p, ch=3, idx=1)
        v0, v1, top = _arb_levels(cfg)
        self.assertEqual(v0, 0.0)                               # 0 V 開始（冷開機）
        self.assertAlmostEqual(v1, 3.0525, places=4)
        self.assertEqual(T.TID_SLOPE["SV10"], "POS")

    def test_run_and_report(self):
        from scope_wave_saver.capture import Capture
        from scope_wave_saver.lecroy import SimBus, SimScope
        from scope_wave_saver.link import Link
        from scope_wave_saver.n6705 import SimN6705
        bus = SimBus(seed=4)
        links = {r: Link(m, lambda m=m: SimScope("SIM", m, bus=bus), log=lambda *_: None)
                 for r, m in (("master", "8208HD"), ("slave", "6104B"))}
        psu = Link("N6705", lambda: SimN6705("SIM", bus=bus), log=lambda *_: None)
        for ln in list(links.values()) + [psu]:
            ln.start()
            assert ln.wait_up(timeout=10)
        p = {"vin": "3.3", "pct": "90/100", "dwell": "0.02s"}
        cfg = dict(count=4, trig_timeout_s=0, base=tempfile.mkdtemp(), prefix="t10",
                   chans={"8208HD": [(i + 1, n) for i, n in enumerate(["CORE", "DDRVPP", "GPIO", "DDRIO", "PHYIO", "NFIO", "NFCORE", "RSTn"])],
                          "6104B": [(1, "VIN"), (2, "VBUS"), (3, "BUSPG"), (4, "IBUS")]},
                   units={"6104B": {4: "A"}},
                   fmt={"png": True, "trc": False, "csv": False, "npz": False}, legend="",
                   trig={"src": "C8", "level": 0.9, "slope": "POS"}, trig_text="",
                   nvme={"on": True, "sim": True, "host": "sim", "auto": True, "settle_s": "0.1", "timeout_s": "1",
                         "retries": "0", "wait_s": 0.1, "gate": False, "sim_seq": "ok,drop"},
                   force_on_miss=True, autoscale_on_miss=False, autoscale={}, html=True,
                   arb={"chans": [{"ch": 3, "label": "CH3", "tpl": "SV10", "p": p}], "sweep_mode": "each",
                        "nsweep": 4, "cases": [], "end": "off", "off_s": 0.1})
        logs = []
        cap = Capture(links, cfg, log=logs.append, psu=psu)
        cap.start()
        cap.th.join(timeout=240)
        for ln in list(links.values()) + [psu]:
            ln.close()
        self.assertEqual(cap.done, 4, "\n".join(logs[-8:]))
        combos = glob.glob(os.path.join(cap.run_dir, "*", "*_波形_合併.png"))
        self.assertEqual(len(combos), 4)
        info = json.load(open(glob.glob(os.path.join(cap.run_dir, "0002_*", "0002_info.json"))[0], encoding="utf-8"))
        self.assertIn("VIN", info["means"])
        self.assertAlmostEqual(info["means"]["VIN"], 3.3, delta=0.15)      # case 2 = 100 % = 3.3 V
        self.assertEqual(sum("ARB 前先下電" in x for x in logs), 4)          # 每個 case 都冷開機
        html = open(os.path.join(cap.run_dir, "報告.html"), encoding="utf-8").read()
        self.assertIn("<th>Input Voltage Percentage</th><th>90 %</th><th>100 %</th>", html)
        self.assertIn("<td>VIN 設定 (V)</td><td><b>2.97</b></td><td><b>3.3</b></td>", html)
        self.assertIn("NVMe 認碟 #1", html)
        self.assertIn("NVMe 認碟 #2", html)
        self.assertIn("PLP（BUSPG &gt; 1 V）", html)
        self.assertIn("VIN = 2.97 V（90 %）", html)
        self.assertIn("Test Result Waveform（主＋輔同一張）", html)


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(os.environ.get("DISPLAY"), "需要 DISPLAY")
class DefaultsPersistTest(unittest.TestCase):
    """12-04「VIN 標稱 3.3 用來 default」＋ 重開程式不再變回 12"""
    def test_default_and_persist(self):
        from scope_wave_saver import gui as G
        p = os.path.join(tempfile.mkdtemp(), "s.json")
        a = G.WaveSaverUI(demo=True, settings=p)
        a.withdraw()
        for tpl in ("SV3", "SV5", "SV10", "SV11", "SV12"):
            self.assertEqual(a.v[f"arb_{tpl}_vin"].get(), "3.3", tpl)
        a.v["arb_SV10_vin"].set("3.0")
        a.v["arb_SV3_t1"].set("2.2/3.3")
        a.autosave()
        a.destroy()
        b = G.WaveSaverUI(demo=True, settings=p)
        b.withdraw()
        self.addCleanup(lambda: b.destroy())
        self.assertEqual(b.v["arb_SV10_vin"].get(), "3.0")
        self.assertEqual(b.v["arb_SV3_t1"].get(), "2.2/3.3")


@unittest.skipUnless(HAVE_U2, "需要 Autotest_tool u2core（U2_TOOL_DIR）")
class HoldVdivTest(unittest.TestCase):
    """12-04「請照目前儀器 H/V 設定值去設到 UI 內」：強制擷取後還原讀回的 V/div，不 Auto scale"""
    def test_restore_instead_of_autoscale(self):
        from scope_wave_saver.capture import Capture
        from scope_wave_saver.lecroy import SimBus, SimScope
        from scope_wave_saver.link import Link
        from scope_wave_saver.n6705 import SimN6705
        bus = SimBus(seed=2)
        links = {r: Link(m, lambda m=m: SimScope("SIM", m, bus=bus), log=lambda *_: None)
                 for r, m in (("master", "8208HD"), ("slave", "6104B"))}
        psu = Link("N6705", lambda: SimN6705("SIM", bus=bus), log=lambda *_: None)
        for ln in list(links.values()) + [psu]:
            ln.start()
            assert ln.wait_up(timeout=10)
        p = {"vin": "3.3", "pct": "100", "dwell": "0.02s"}
        cfg = dict(count=1, trig_timeout_s=0, base=tempfile.mkdtemp(), prefix="hv",
                   chans={"8208HD": [(8, "RSTn")], "6104B": [(1, "VIN")]},
                   fmt={"png": False, "trc": False, "csv": False, "npz": False}, legend="",
                   trig={"src": "C8", "level": 0.9, "slope": "NEG"}, trig_text="",       # ↓ 不會發生 → 強制擷取
                   force_on_miss=True, autoscale_on_miss=True, html=False,
                   autoscale={"6104B": [{"ch": 1, "vmax": 3.3}]},
                   vhold={"6104B": [{"ch": 1, "vdiv": 0.5, "offset": -1.5}]},
                   arb={"chans": [{"ch": 3, "label": "CH3", "tpl": "SV10", "p": p}], "sweep_mode": "each",
                        "nsweep": 1, "cases": [], "end": "off", "off_s": 0.1})
        logs = []
        cap = Capture(links, cfg, log=logs.append, psu=psu)
        cap.start()
        cap.th.join(timeout=120)
        vd = links["slave"].call(lambda d: (d.vdiv.get(1), d.voff.get(1)))
        for ln in list(links.values()) + [psu]:
            ln.close()
        self.assertTrue(any("還原 6104B V/div" in x for x in logs), "\n".join(logs[-6:]))
        self.assertFalse(any(x.startswith("Auto scale（") for x in logs))
        self.assertEqual(vd, (0.5, -1.5))


class PerScopeTimebaseTest(unittest.TestCase):
    """12-04「master:2.0ms;slave:10ms」：主、輔各自的 T/div／Delay，讀回、套用都分開"""
    def test_read_and_write(self):
        from scope_wave_saver import gui as G
        a = G.WaveSaverUI(demo=True, settings=os.path.join(tempfile.mkdtemp(), "s.json"))
        self.addCleanup(lambda: a.destroy())
        a.update()

        class Dev:
            sim = False

            def __init__(self, td, dl):
                self.r = {"TIME_DIV?": f"TDIV {td}", "TRIG_DELAY?": f"TRDL {dl}"}
                self.sent = []

            def q(self, c):
                return self.r.get(c.strip(), "0")

            def w(self, c):
                self.sent.append(c)
        dm, ds = Dev("2.0E-3", "-3E-3"), Dev("10E-3", "-20E-3")
        a._read_hv(G.MASTER_DEF, dm)
        a._read_hv(G.SLAVE_DEF, ds)
        while not a.q_ui.empty():
            k, *x = a.q_ui.get()
            if k == "call":
                x[0]()
        self.assertEqual((a.v["tdiv"].get(), a.v["delay"].get()), ("0.002", "-0.003"))
        self.assertEqual((a.v["tdiv_s"].get(), a.v["delay_s"].get()), ("0.01", "-0.02"))
        # 新欄位真的畫在畫面上
        labels = []

        def walk(w):
            for c in w.winfo_children():
                try:
                    if c.winfo_class() == "TLabel" and "T/div" in str(c.cget("text")):
                        labels.append(c)
                except Exception:  # noqa: BLE001
                    pass
                walk(c)
        walk(a)
        self.assertEqual(sorted(str(x.cget("text")).strip() for x in labels), ["主 T/div", "輔 T/div"])

        class Ln:
            def __init__(self, d):
                self.d, self.up = d, True

            def call(self, fn):
                return fn(self.d)
        a.links = {G.MASTER_DEF: Ln(dm), G.SLAVE_DEF: Ln(ds)}
        a._bg = lambda *x: None
        import threading as T
        before = set(T.enumerate())
        a.write_trigger()
        for t in set(T.enumerate()) - before:
            t.join(timeout=5)
        self.assertIn("TIME_DIV 0.002", dm.sent)
        self.assertIn("TIME_DIV 0.01", ds.sent)
        self.assertNotIn("TIME_DIV 0.002", ds.sent)


class ExpectGen5Test(unittest.TestCase):
    """12-04「正常要 gen5 4lane」：預期 link 預設 Gen5 x4，低於判 FAIL"""
    def test_judge(self):
        from scope_wave_saver import nvmecheck as NV
        ok = NV.judge([{"serial": "A", "link": "32GT/s x4"}], expected="Gen5 x4")
        self.assertEqual(ok["result"], NV.OK)
        self.assertEqual(ok["link"], "Gen5 x4")
        for lk in ("16GT/s x4", "32GT/s x2"):
            self.assertNotEqual(NV.judge([{"serial": "A", "link": lk}], expected="Gen5 x4")["result"], NV.OK, lk)

    def test_gui_default(self):
        from scope_wave_saver import gui as G
        a = G.WaveSaverUI(demo=True, settings=os.path.join(tempfile.mkdtemp(), "s.json"))
        self.addCleanup(lambda: a.destroy())
        self.assertEqual(a.v["nvme_expect"].get(), "Gen5 x4")


class CaseProgressTest(unittest.TestCase):
    """12-04「每個在跑 test case 沒有進度嗎?」：case 表「進度」欄 ＋ 進度列顯示第幾個、哪個 case、已花時間"""
    def test_progress_marks(self):
        from scope_wave_saver import gui as G
        a = G.WaveSaverUI(demo=True, settings=os.path.join(tempfile.mkdtemp(), "s.json"))
        self.addCleanup(lambda: a.destroy())
        a.v["arb_tpl"].set("SV10")
        a._case_fill()
        a.update()

        class Cap:
            running = True
            cfg = {"count": 7}
        a.cap = Cap()
        a._run_tpl, a._run_case, a._run_t0, a._run_t00, a._prog_d = "SV10", None, None, G.time.monotonic(), None
        a._case_stat["SV10"] = {}
        a._on_cap("progress", {"n": 0, "N": 7, "seq": 1, "state": "nvme", "msg": "等測試主機 rescan 認盤",
                               "case_idx": 0, "case_txt": "Case 1 90 %"})
        tv = a.tv_case
        self.assertTrue(tv.set("0", "stat").startswith("▶ 認碟中"))
        self.assertIn("跑第 1 / 7 個（Case 1 90 %）", a.v_prog.get())
        a._on_cap("captured", {"seq": 1, "N": 7, "missed": True, "msg": "x", "arb": "", "nvme": None})
        self.assertTrue(tv.set("0", "stat").startswith("✗ 未觸發"))
        self.assertIn("st_fail", tv.item("0", "tags"))
        # 欄位真的看得到
        a.geometry("1920x1080")
        a.update()
        self.assertIn("stat", tv["displaycolumns"] if tv["displaycolumns"] != ("#all",) else tv["columns"])


class ProgTickTest(unittest.TestCase):
    """12-04 實機：「已花時間／總計」不會動 → 計時器要在擷取開始後才啟動，開始前認碟（還沒有 case）也要走"""
    def test_tick_updates_total(self):
        from scope_wave_saver import gui as G
        a = G.WaveSaverUI(demo=True, settings=os.path.join(tempfile.mkdtemp(), "s.json"))
        self.addCleanup(lambda: a.destroy())

        class Cap:
            running = True
            cfg = {"count": 7}
        a.cap = Cap()
        a._run_tpl, a._run_case, a._run_t0, a._run_t00 = None, None, None, G.time.monotonic() - 65
        a._prog_d = {"n": 0, "N": 7, "seq": 0, "state": "nvme", "msg": "等測試主機 rescan 認盤"}
        a._prog_tick()
        self.assertIn("總計 1:05", a.v_prog.get())
        self.assertNotIn("認盤：等測試主機", a.v_prog.get())
        a.cap.running = False


class ComboAxesTest(unittest.TestCase):
    """12-04「刻度一樣有錯位」「並非每張圖都一樣位置」「label 全在一起看不出來」"""
    def test_spread(self):
        from scope_wave_saver.figs import _spread
        ys = _spread([1.0, 1.01, 1.02, 3.3], -0.2, 4.0, 0.3)
        s = sorted(ys)
        self.assertTrue(all(b - a >= 0.3 - 1e-9 for a, b in zip(s, s[1:])))
        self.assertTrue(all(-0.2 <= y <= 4.0 for y in ys))

    def test_fixed_limits(self):
        import numpy as np
        from matplotlib.figure import Figure
        from scope_wave_saver import figs as FG
        seen = []
        orig = Figure.savefig

        def spy(fig, path, *a, **k):
            ax = fig.axes[0]
            seen.append((ax.get_xlim(), ax.get_ylim(), len(ax.texts)))
            return orig(fig, path, *a, **k)
        Figure.savefig = spy
        self.addCleanup(lambda: setattr(Figure, "savefig", orig))
        t = np.linspace(-0.01, 0, 500)
        ts = np.linspace(-0.3, 0.2, 500)
        for slave_on in (True, False):                      # 輔沒觸發（沒資料）那張刻度也要一樣
            w = {("8208HD", 8): (t, np.where(t > -0.002, 1.8, 0.0))}
            if slave_on:
                w[("6104B", 1)] = (ts, np.where(ts > -0.05, 3.3, 0.0))
            FG.combined_png(w, {"8208HD": [(8, "RSTn")], "6104B": [(1, "VIN")]}, {}, "6104B", "8208HD",
                            os.path.join(tempfile.mkdtemp(), "c.png"), xlim=(-0.1, 0.0), ylim=(-0.2, 4.0))
        self.assertEqual(seen[0][:2], seen[1][:2])
        self.assertEqual(seen[0][0], (-100.0, 0.0))
        self.assertEqual(seen[0][2], 2)                     # 每條線各一個標籤


class ReadBackTriggerTest(unittest.TestCase):
    """12-04「做一個讀回儀器設定，因為會人工設好」：觸發通道／準位／斜率也讀回；頂列有按鈕"""
    def test_trigger_readback(self):
        from scope_wave_saver import gui as G
        a = G.WaveSaverUI(demo=True, settings=os.path.join(tempfile.mkdtemp(), "s.json"))
        self.addCleanup(lambda: a.destroy())
        a.geometry("1920x1080")
        a.update()

        class Dev:
            r = {"TIME_DIV?": "1E-3", "TRIG_DELAY?": "5E-3", "TRIG_SELECT?": "TRSE EDGE,SR,C1,HT,OFF",
                 "C1:TRIG_LEVEL?": "C1:TRLV 0.45 V", "C1:TRIG_SLOPE?": "C1:TRSL NEG"}

            def q(self, c):
                return self.r.get(c.strip(), "0")
        puts = []
        a._read_hv(G.MASTER_DEF, Dev(), puts)
        for f in puts:
            f()
        self.assertEqual(a.v["trig_src"].get().split()[0], "C1")
        self.assertEqual(a.v["trig_level"].get(), "0.45")
        self.assertEqual(a.v["trig_slope"].get(), "NEG")
        btns = []

        def walk(w):
            for c in w.winfo_children():
                if c.winfo_class() == "TButton" and str(c.cget("text")) == "⇩ 讀回儀器設定":
                    btns.append(c)
                walk(c)
        walk(a)
        self.assertGreaterEqual(len(btns), 1)
        self.assertTrue(any(b.winfo_ismapped() and b.winfo_height() > 10 for b in btns))


class PretrigTest(unittest.TestCase):
    """12-04 實機：輔 50 ms/div、Delay 0.719 s → arm 後要等 0.969 s 收滿觸發前資料才啟動 ARB"""
    def test_pretrig(self):
        from scope_wave_saver.capture import pretrig_s

        class L:
            def __init__(self, td, dl):
                self.r = {"TIME_DIV?": str(td), "TRIG_DELAY?": str(dl)}

            def q(self, c):
                return self.r[c]
        self.assertAlmostEqual(pretrig_s(L(0.05, 0.719)), 0.969)
        self.assertAlmostEqual(pretrig_s(L(0.001, 0.00508)), 0.01008)
        self.assertEqual(pretrig_s(L(0.01, -0.06)), 0.0)
