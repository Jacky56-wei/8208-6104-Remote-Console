# -*- coding: utf-8 -*-
"""認到 NVMe 才跑下一個 case（2026-12-02 使用者：「每個 test case loop 認到 nvme 後再跑下個 test case loop 一直重複，
並紀錄波形和 report」）。示範：模擬示波器＋模擬 N6705＋模擬測試主機（sim_seq 控制每次 rescan 的情境）。"""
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
try:
    import u2core.arbmodule  # noqa: F401
    HAVE_U2 = True
except Exception:  # noqa: BLE001
    HAVE_U2 = False


def _run(sim_seq, gate_s, cases=(0, 1), pre=False, gate_fail=None, extra_nvme=None):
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
    p = {"vin": "12", "t": "10/20", "off": "0.2s"}
    cfg = dict(count=len(cases), trig_timeout_s=0, base=tempfile.mkdtemp(), prefix="g",
               chans={"8208HD": [(8, "RSTn")], "6104B": [(1, "VIN")]},
               fmt={"png": True, "trc": False, "csv": True, "npz": False}, legend="",
               trig={"src": "C8", "level": 6.0, "slope": "NEG"}, trig_text="",
               nvme={"on": True, "sim": True, "host": "sim", "auto": True, "settle_s": "0.1", "timeout_s": "1",
                     "retries": "0", "wait_s": 0.1, "gate": True, "gate_s": gate_s, "sim_seq": sim_seq, "pre": pre,
                     **({"gate_fail": gate_fail} if gate_fail else {}), **(extra_nvme or {})},
               force_on_miss=True, autoscale_on_miss=False, autoscale={}, html=True,
               arb={"chans": [{"ch": 3, "label": "CH3", "tpl": "SV11", "p": p, "keep_v": 12.0}], "sweep_mode": "each",
                    "nsweep": len(cases), "cases": list(cases), "end": "off"})
    logs = []
    cap = Capture(links, cfg, log=logs.append, psu=psu)
    cap.start()
    cap.th.join(timeout=180)
    for ln in list(links.values()) + [psu]:
        ln.close()
    sp = os.path.join(cap.run_dir, "summary.csv")
    rows = []
    if os.path.isfile(sp):
        with open(sp, encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
    return cap, rows, logs


@unittest.skipUnless(HAVE_U2, "需要 Autotest_tool u2core（U2_TOOL_DIR）")
class NvmeGateTest(unittest.TestCase):
    def test_wait_until_recognised_then_next_case(self):
        # case 1：第一次 drop → 再 rescan：drop → ok（認到）→ 跑 case 2：ok
        cap, rows, logs = _run("drop,drop,ok,ok", gate_s=60)
        self.assertEqual(len(rows), 2, logs[-6:])
        self.assertEqual([r["NVMe 判定"] for r in rows], ["OK", "OK"])
        self.assertIn("再 rescan 2 次", rows[0]["NVMe 說明"])
        info = json.load(open([os.path.join(r, f) for r, _d, fs in os.walk(cap.run_dir) for f in fs
                               if f == "0001_info.json"][0], encoding="utf-8"))
        self.assertEqual(info["nvme"]["gate"]["rescans"], 2)
        self.assertEqual(info["nvme"]["gate"]["first"], "掉盤")
        self.assertTrue(os.path.isfile(os.path.join(cap.run_dir, "報告.html")))

    def test_never_recognised_stops(self):
        cap, rows, logs = _run("drop", gate_s=2, cases=(0, 1))
        self.assertEqual(len(rows), 1, logs[-6:])                 # case 2 沒跑
        self.assertEqual(rows[0]["NVMe 判定"], "掉盤")
        self.assertIn("仍認不到 → 停止", rows[0]["NVMe 說明"])
        self.assertTrue(any("仍認不到 NVMe → 停止擷取" in x for x in logs))
        self.assertTrue(os.path.isfile(os.path.join(cap.run_dir, "報告.html")))   # 停了也有報告

    def test_never_recognised_next_case(self):
        """12-04「ramp 超出一定值就會認不到 NVMe」：選「記 FAIL、繼續」→ 每個 case 都跑，認不到的記 FAIL"""
        cap, rows, logs = _run("drop", gate_s=2, cases=(0, 1), gate_fail="next")
        self.assertEqual(len(rows), 2, logs[-6:])                 # case 2 照跑
        self.assertEqual([r["NVMe 判定"] for r in rows], ["掉盤", "掉盤"])
        self.assertIn("記 FAIL、繼續下一個 case", rows[0]["NVMe 說明"])
        self.assertEqual(cap.gate_fails, [1, 2])
        self.assertFalse(any("停止擷取" in x for x in logs))
        self.assertTrue(os.path.isfile(os.path.join(cap.run_dir, "報告.html")))

    def test_next_case_precheck_still_blocks(self):
        """開始前沒認到：就算選「繼續」也不開始（DUT 根本沒在線上）"""
        cap, rows, logs = _run("drop", gate_s=2, pre=True, gate_fail="next")
        self.assertEqual(rows, [])

    def test_precheck_before_first_case(self):
        """12-02「開始前先認碟」：開始前 drop → 再 rescan ok → 才跑 case 1、2（之後每個 case 後照樣認碟）"""
        cap, rows, logs = _run("drop,ok,ok,ok", gate_s=60, pre=True)
        self.assertEqual(len(rows), 2, logs[-6:])
        self.assertEqual([r["NVMe 判定"] for r in rows], ["OK", "OK"])
        pre = json.load(open(os.path.join(cap.run_dir, "nvme_開始前.json"), encoding="utf-8"))
        self.assertEqual(pre["result"], "OK")
        self.assertEqual(pre["gate"]["first"], "掉盤")
        i_pre = next(i for i, x in enumerate(logs) if "開始前認碟 OK" in x)
        i_arb = next(i for i, x in enumerate(logs) if "ARB" in x and "第 1 次" in x)
        self.assertLess(i_pre, i_arb)

    def test_precheck_fail_never_starts(self):
        cap, rows, logs = _run("drop", gate_s=2, pre=True)
        self.assertEqual(rows, [])                                # 一個 case 都沒跑
        self.assertTrue(any("開始前" in x and "不開始" in x for x in logs), logs[-6:])
        psu_sent = [x for x in logs if ("INIT:TRAN" in x or "下載" in x) and "開始前" not in x]
        self.assertEqual(psu_sent, [])
        pre = json.load(open(os.path.join(cap.run_dir, "nvme_開始前.json"), encoding="utf-8"))
        self.assertTrue(pre["gate"]["timeout"])


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(HAVE_U2, "需要 Autotest_tool u2core（U2_TOOL_DIR）")
class DowngradeNoLoopTest(unittest.TestCase):
    """12-04 實機：預期 Gen5 x4、實際 Gen4 x4（降速）→ 碟有認到：不再 rescan、不重開主機，判 FAIL 繼續"""
    def test_down_speed_continues(self):
        cap, rows, logs = _run("ok,down_speed,ok", gate_s=30, cases=(0, 1))
        self.assertEqual(len(rows), 2, logs[-6:])
        self.assertEqual([r["NVMe 判定"] for r in rows], ["OK", "降速"])   # 以前會再 rescan 變成 OK
        self.assertFalse(any("再 rescan 第" in x for x in logs))


@unittest.skipUnless(HAVE_U2, "需要 Autotest_tool u2core（U2_TOOL_DIR）")
class RebootEachCaseTest(unittest.TestCase):
    """12-04「每次完一個 test case，就重開機上下一個 arb，不然會有 VBUS 存在 1 V 問題」"""
    def test_reboot_between_cases(self):
        calls = []

        def fake_reboot(log, stop_evt, during_off=None):
            calls.append("reboot")
            if during_off is not None:
                calls.append(during_off())
            return True, "測試主機已重開（模擬）"
        cap, rows, logs = _run("ok,ok,ok,ok", gate_s=30, cases=(0, 1, 2), extra_nvme={"reboot_each": fake_reboot})
        self.assertEqual(len(rows), 3, logs[-6:])
        self.assertEqual(calls.count("reboot"), 2)                   # 3 個 case → 中間重開 2 次（最後一個不重開）
        self.assertTrue(all("CH3 放電到" in c and "停在 0 V" in c for c in calls if c != "reboot"), calls)
        self.assertTrue(any("PS_ON 重開測試主機" in x for x in logs))

    def test_off_by_default_none(self):
        cap, rows, logs = _run("ok,ok,ok", gate_s=30, cases=(0, 1))
        self.assertFalse(any("PS_ON 重開測試主機，主機斷電期間" in x for x in logs))
