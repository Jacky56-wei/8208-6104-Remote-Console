# -*- coding: utf-8 -*-
"""Test ID 3／5／10／11／12 ARB（arbtpl.TESTIDS）＋「沒觸發也存波形＋Auto scale」（capture 強制擷取）。

2026-11-29 使用者：「這個 Ui tool 定義給 3/5/10/11/12 用即可」「沒觸發也可存波形 +auto scale」
離線：SimScope ＋ SimN6705（示範模式），不接實機。
"""
from __future__ import annotations

import csv
import glob
import os
import sys
import tempfile
import time
import unittest

os.environ.setdefault("U2_TOOL_DIR", os.environ.get("U2_TOOL_DIR") or "/workspace/Autotest_tool")
_TOOL = os.environ["U2_TOOL_DIR"]
if os.path.isdir(os.path.join(_TOOL, "u2core")) and _TOOL not in sys.path:
    sys.path.insert(0, _TOOL)

try:
    from u2core import arbmodule as AM
    from u2core import vinsv as SV
    HAVE_U2 = True
except Exception:  # noqa: BLE001
    HAVE_U2 = False

from scope_wave_saver import arbtpl as T


U2_OLD = {"vin": "12", "SV5": {"v1": "4", "rv1": "9", "step": "0.5"},
          "SV10": {"pct": "80/85/90/95/100/105/110/115/120"}}   # 12-04 前的 U.2 預設（預設改成 M.2 3.3 V 之後，這裡照舊測 U.2）


def _defaults(tpl, **kw):
    p = {k: d for k, _l, d, _u, _s in T.FIELDS[tpl]}
    if "vin" in p:
        p["vin"] = U2_OLD["vin"]
    p.update(U2_OLD.get(tpl, {}))
    p.update(kw)
    return p


@unittest.skipUnless(HAVE_U2, "需要 Autotest_tool u2core（U2_TOOL_DIR）")
class TestIdTemplateTest(unittest.TestCase):
    def test_case_counts(self):
        want = {"SV3": 2 * len(SV.RAMP_T1_MS), "SV5": 2, "SV10": len(SV.MARGIN), "SV11": 6, "SV12": len(SV.ID12_PATTERNS)}
        for tpl, n in want.items():
            self.assertEqual(T.n_sweep(tpl, _defaults(tpl)), n, tpl)

    def test_all_cases_validate(self):
        for tpl in T.TESTIDS:
            p = _defaults(tpl)
            for i in range(T.n_sweep(tpl, p)):
                c = T.build(tpl, p, ch=3, idx=i)
                err, _w = AM.validate(c)
                self.assertEqual(err, [], f"{tpl} case {i + 1}: {err}")
                self.assertEqual(c.channel, 3)

    def test_sv3_same_as_vinsv(self):
        p = _defaults("SV3")
        c = T.build("SV3", p, idx=1)                 # 第 2 個 case = 1.65 ms Ramp down
        ref = SV.ramp_config("down", SV.RAMP_T1_MS[0] / 1000.0, vin=12.0, channel=1)
        self.assertEqual(c.shape, "RAMP")
        self.assertEqual(c.params["RAMP"], ref.params["RAMP"])
        self.assertTrue(c.last_value)                 # 停在最後值：上／下交替時不先跳回 DC
        self.assertEqual(T.n_sweep("SV3", _defaults("SV3", dir="上")), len(SV.RAMP_T1_MS))

    def test_sv10_uses_table_voltages_and_vmax(self):
        p = _defaults("SV10", dwell="0.1s")
        got = [T.build("SV10", p, idx=i).steps[-1][0] for i in range(T.n_sweep("SV10", p))]   # 12-04：steps[0] = 0 V（冷開機）
        self.assertEqual(got, [v for _pct, v in SV.MARGIN])
        self.assertAlmostEqual(T.vmax("SV10", p), 14.4)

    def test_sv11_off_first_then_on_t(self):
        c = T.build("SV11", _defaults("SV11"), idx=4)   # case 5：t 150 ms
        self.assertEqual(c.steps[0][0], 0.0)            # 先 OFF（t 計時起點前）
        self.assertAlmostEqual(c.steps[0][1], 2.0)
        self.assertEqual(c.steps[1][0], 12.0)
        self.assertAlmostEqual(c.steps[1][1], 0.150)    # ON t
        self.assertEqual(c.steps[2][0], 0.0)            # OFF 2 s
        self.assertAlmostEqual(c.steps[2][1], 2.0)
        d = T.describe("SV11", _defaults("SV11"), 4)
        self.assertEqual((d["test_id"], d["case"]), (11, 5))
        self.assertIn("boost", d["point"])

    def test_sv5_steps_cross_reset_threshold(self):
        p = _defaults("SV5")
        f, r = T.build("SV5", p, idx=0), T.build("SV5", p, idx=1)
        self.assertEqual(f.shape, "STA")
        self.assertEqual((f.p("v0"), f.p("v1"), f.p("n")), (12.0, 4.0, 16))       # 0.5 V／階
        self.assertEqual((r.p("v0"), r.p("v1"), r.p("n")), (0.0, 9.0, 18))
        self.assertAlmostEqual(f.p("t1"), 16 * 0.02)
        # 結束電壓要越過 resetprofile 的 H→L／L→H 門檻
        from u2core import resetprofile as RP
        self.assertLess(f.p("v1"), float(RP.PARAMS["U2"]["Reset H→L min (V)"]))
        self.assertGreater(r.p("v1"), float(RP.PARAMS["U2"]["Reset L→H max (V)"]))

    def test_sv12_patterns(self):
        p = _defaults("SV12", pat="2")
        self.assertEqual(T.n_sweep("SV12", p), 1)
        c = T.build("SV12", p)
        self.assertAlmostEqual(min(s[0] for s in c.steps), 6.0)
        with self.assertRaises(ValueError):
            T.n_sweep("SV12", _defaults("SV12", pat="5"))

    def test_m2_vin(self):
        c = T.build("SV10", _defaults("SV10", vin="3.3"), idx=0)
        self.assertAlmostEqual(c.steps[-1][0], 3.3 * 0.8)
        c = T.build("SV12", _defaults("SV12", vin="3.3"), idx=0)
        self.assertAlmostEqual(min(s[0] for s in c.steps), 1.65)


@unittest.skipUnless(HAVE_U2, "需要 Autotest_tool u2core（U2_TOOL_DIR）")
class ForcedCaptureTest(unittest.TestCase):
    """示範模式整段跑：SimBus ＋ 兩台 SimScope ＋ SimN6705 → Capture"""

    def _run(self, tpl, p, force=True, plan=None, slope=None):
        from scope_wave_saver.capture import Capture
        from scope_wave_saver.lecroy import SimBus, SimScope
        from scope_wave_saver.link import Link
        from scope_wave_saver.n6705 import SimN6705
        bus = SimBus(seed=1)
        links = {}
        for role, m in (("master", "8208HD"), ("slave", "6104B")):
            links[role] = Link(m, lambda m=m: SimScope("SIM", m, bus=bus), log=lambda *_: None)
        psu = Link("N6705", lambda: SimN6705("SIM", bus=bus), log=lambda *_: None)
        for ln in list(links.values()) + [psu]:
            ln.start()
            self.assertTrue(ln.wait_up(timeout=10))
        base = tempfile.mkdtemp()
        n = T.n_sweep(tpl, p)
        chans = {"8208HD": [(i + 1, nm) for i, nm in enumerate(["CORE", "DDRVPP", "GPIO", "DDRIO", "PHYIO", "NFIO", "NFCORE", "RSTn"])],
                 "6104B": [(1, "VIN"), (2, "VBUS"), (3, "BUSPG"), (4, "IBUS")]}
        cfg = dict(count=n, trig_timeout_s=0, base=base, prefix="t", chans=chans, fmt={"png": False, "trc": False, "csv": True,
                   "npz": False, "pm": False}, pm={}, rails=None, seq_on=True, legend="", trig={"src": "C8", "level": 0.9,
                   "slope": slope or T.TID_SLOPE[tpl]}, trig_text="", nvme={}, force_on_miss=force, autoscale_on_miss=force,
                   autoscale=plan or {"6104B": [{"ch": 1, "vmax": 14.4}], "8208HD": [{"ch": 1, "vmax": 0.84}]},
                   arb={"chans": [{"ch": 3, "label": "VIN 12V", "tpl": tpl, "p": p, "keep_v": 12.0}], "sweep_mode": "each",
                        "nsweep": n, "end": "off"})
        logs = []
        self._ev = []
        cap = Capture(links, cfg, log=logs.append, psu=psu, emit=lambda k, d: self._ev.append((k, d)))
        cap.start()
        cap.th.join(timeout=120)
        self.assertFalse(cap.running, "擷取沒結束")
        for ln in list(links.values()) + [psu]:
            try:
                ln.close()
            except Exception:  # noqa: BLE001
                pass
        return cap, logs

    def _rows(self, cap, name):
        with open(os.path.join(cap.run_dir, name), encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))

    def test_sv10_no_trigger_forced_and_saved(self):
        p = _defaults("SV10", pct="90/110", dwell="0.05s")
        cap, logs = self._run("SV10", p, slope="NEG")      # 12-04 起 Test ID 10 冷開機 RSTn ↑；用 ↓ 造「沒觸發」
        rows = self._rows(cap, "TestID_結果.csv")
        self.assertEqual([r["Case"] for r in rows], ["1", "2"])
        self.assertTrue(all(r["觸發"] == "未觸發 → 強制擷取" for r in rows))
        self.assertTrue(all(r["Test ID"] == "Test ID 10" for r in rows))
        self.assertTrue(all(r["PC recognition"] == "N/A" for r in rows))
        summ = self._rows(cap, "summary.csv")
        self.assertEqual([r["觸發方式"] for r in summ], ["未觸發 → 強制擷取"] * 2)
        # 波形有存（強制擷取）
        self.assertEqual(len(glob.glob(os.path.join(cap.run_dir, "000*_*", "*_輔_6104B_C1_VIN.csv"))), 2)
        self.assertTrue(any("Auto scale" in x for x in logs), logs[-5:])
        # Auto scale 調完讀回 V/div → emit("vdiv") 帶回 GUI ③ 通道表
        vd = [d for k, d in self._ev if k == "vdiv"]
        self.assertTrue(vd and {d["model"] for d in vd} == {"8208HD", "6104B"})
        c1 = [r for d in vd if d["model"] == "6104B" for r in d["rows"] if r["ch"] == 1]
        from u2core.scopescale import best_vdiv
        self.assertEqual(c1[-1]["vdiv"], best_vdiv(14.4)[0])
        self.assertTrue(any("FRTR" in x for x in logs))

    def test_force_off_keeps_old_behavior(self):
        p = _defaults("SV10", pct="90", dwell="0.05s")
        cap, logs = self._run("SV10", p, force=False, slope="NEG")
        rows = self._rows(cap, "TestID_結果.csv")
        self.assertEqual(rows[0]["觸發"], "未觸發（沒存波形）")
        self.assertEqual(glob.glob(os.path.join(cap.run_dir, "000*_*")), [])
        self.assertFalse(any("Auto scale" in x for x in logs))

    def test_sv11_triggered_and_na_rows(self):
        p = _defaults("SV11", t="10", off="0.2s")
        cap, _logs = self._run("SV11", p)
        rows = self._rows(cap, "TestID_結果.csv")
        self.assertEqual(rows[0]["觸發"], "主觸發")
        self.assertEqual(rows[0]["Point"], "Immediate after ON (1)")
        self.assertEqual([r["Case"] for r in rows[1:]], ["7", "8", "9", "10"])
        self.assertTrue(all(r["PC recognition"] == "N/A" and "UART" in r["Notes"] for r in rows[1:]))


if __name__ == "__main__":
    unittest.main()
