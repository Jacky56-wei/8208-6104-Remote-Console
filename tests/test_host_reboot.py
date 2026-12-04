# -*- coding: utf-8 -*-
"""2026-12-04 使用者：「你可以透過 PS_ON relay 去讓主機重開」
- hostpower.cycle：PS_ON 放開 → 等連線斷 → 拉低 → 等連回；結束一定拉回開機
- 認碟關卡：認不到 → 重開主機再 rescan（開始前：認到就開始；case 後：記 FAIL＋重開後結果、繼續）"""
from __future__ import annotations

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

from scope_wave_saver import hostpower as HP


class FakeRelay:
    def __init__(self):
        self.seq, self.host_state = [], None

    def host(self, on):
        self.seq.append(bool(on))
        self.host_state = bool(on)

    def desc(self):
        return "假繼電器"


class Clock:
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


class CycleTest(unittest.TestCase):
    def test_during_off_runs_before_power_on(self):
        clk, r = Clock(), FakeRelay()
        seen = []

        def during():
            seen.append(list(r.seq))
            return "DUT 上下電"
        logs = []
        ok, _ = HP.cycle(r, self._state(clk, r), log=logs.append, sleep=clk.sleep, now=clk.now, settle_s=0, during_off=during)
        self.assertTrue(ok)
        self.assertEqual(seen, [[False]])                      # 放開之後、拉低之前
        self.assertIn("DUT 上下電", logs)

    def _state(self, clk, relay, drop_after=12.0, boot_after=60.0):
        """模擬主機：PS_ON 放開後 drop_after 秒連線斷；拉低後 boot_after 秒連回"""
        st = {"off_at": None, "on_at": None}

        def state():
            if relay.seq and relay.seq[-1] is False and st["off_at"] is None:
                st["off_at"] = clk.t
            if relay.seq and relay.seq[-1] is True and len(relay.seq) >= 2 and st["on_at"] is None:
                st["on_at"] = clk.t
            if st["on_at"] is not None:
                return "ok" if clk.t - st["on_at"] >= boot_after else "lost"
            if st["off_at"] is not None and clk.t - st["off_at"] >= drop_after:
                return "lost"
            return "ok"
        return state

    def test_cycle_ok(self):
        clk, r = Clock(), FakeRelay()
        logs = []
        ok, msg = HP.cycle(r, self._state(clk, r), log=logs.append, sleep=clk.sleep, now=clk.now, settle_s=0)
        self.assertTrue(ok, msg)
        self.assertEqual(r.seq, [False, True])
        self.assertIn("重新連上", msg)

    def test_slow_lost_detection(self):
        """實機：放開 40 s 內連線還顯示 ok、開機後才看到斷線 → 要等「斷線 → 再連上」才算完成"""
        clk, r = Clock(), FakeRelay()
        st = {"on_at": None}

        def state():
            if len(r.seq) >= 2 and st["on_at"] is None:
                st["on_at"] = clk.t
            if st["on_at"] is None:
                return "ok"                                   # 斷電期間一直是舊連線
            dt = clk.t - st["on_at"]
            return "ok" if dt < 30 else ("lost" if dt < 60 else "ok")
        ok, msg = HP.cycle(r, state, sleep=clk.sleep, now=clk.now, settle_s=0)
        self.assertTrue(ok, msg)
        self.assertIn("開機 6", msg)                           # 60 s 後才算回來，不是 30 s 前的舊連線

    def test_never_lost_reports_wiring(self):
        clk, r = Clock(), FakeRelay()
        ok, msg = HP.cycle(r, lambda: "ok", sleep=clk.sleep, now=clk.now, boot_s=60, settle_s=0)
        self.assertFalse(ok)
        self.assertIn("PS_ON", msg)

    def test_never_back(self):
        clk, r = Clock(), FakeRelay()
        ok, msg = HP.cycle(r, self._state(clk, r, boot_after=1e9), sleep=clk.sleep, now=clk.now, boot_s=60, settle_s=0)
        self.assertFalse(ok)
        self.assertEqual(r.seq[-1], True)                      # 一定拉回開機

    def test_exception_restores_power(self):
        clk, r = Clock(), FakeRelay()

        def bad():
            if r.seq == [False]:
                raise RuntimeError("讀狀態失敗")
            return "ok"
        ok, msg = HP.cycle(r, bad, sleep=clk.sleep, now=clk.now)
        self.assertFalse(ok)
        self.assertEqual(r.seq[-1], True)


def _run(sim_seq, reboot_result=True, pre=True, gate_s=2):
    from scope_wave_saver.capture import Capture
    from scope_wave_saver.lecroy import SimBus, SimScope
    from scope_wave_saver.link import Link
    from scope_wave_saver.n6705 import SimN6705
    bus = SimBus(seed=7)
    links = {r: Link(m, lambda m=m: SimScope("SIM", m, bus=bus), log=lambda *_: None)
             for r, m in (("master", "8208HD"), ("slave", "6104B"))}
    psu = Link("N6705", lambda: SimN6705("SIM", bus=bus), log=lambda *_: None)
    for ln in list(links.values()) + [psu]:
        ln.start()
        assert ln.wait_up(timeout=10)
    calls, box = [], {}

    def reboot(log, stop_evt, during_off=None):
        calls.append(1)
        if during_off is not None:                # 跟實機一樣：主機斷電期間做 DUT 上下電
            m = during_off()
            if m:
                log(m)
        if reboot_result:                       # 模擬：重開後認得到（之後一直 ok）
            box["cap"]._nv._seq_list = ["ok"]
            return True, "測試主機重開完成（假）"
        return False, "繼電器開不起來（假）"
    p = {"vin": "3.3", "t1": "2.2", "dir": "上"}
    cfg = dict(count=2, trig_timeout_s=0, base=tempfile.mkdtemp(), prefix="h",
               chans={"8208HD": [(8, "RSTn")], "6104B": [(1, "VIN")]},
               fmt={"png": True, "trc": False, "csv": False, "npz": False}, legend="",
               trig={"src": "C8", "level": 0.9, "slope": "EITHER"}, trig_text="",
               nvme={"on": True, "sim": True, "host": "sim", "auto": True, "settle_s": "0.1", "timeout_s": "1",
                     "retries": "0", "wait_s": 0.1, "gate": True, "gate_s": gate_s, "sim_seq": sim_seq, "pre": pre,
                     "gate_fail": "next", "reboot": reboot},
               force_on_miss=True, autoscale_on_miss=False, autoscale={}, html=True,
               arb={"chans": [{"ch": 3, "label": "CH3", "tpl": "SV3", "p": p}], "sweep_mode": "each",
                    "nsweep": 1, "cases": [0], "end": "off", "off_s": 0.1})
    logs = []
    cap = Capture(links, cfg, log=logs.append, psu=psu)
    box["cap"] = cap
    cap.start()
    cap.th.join(timeout=180)
    for ln in list(links.values()) + [psu]:
        ln.close()
    return cap, logs, calls


@unittest.skipUnless(HAVE_U2, "需要 Autotest_tool u2core（U2_TOOL_DIR）")
class GateRebootTest(unittest.TestCase):
    def test_pre_reboot_then_start(self):
        # 開始前：drop（一直 rescan 到逾時）→ 重開後 ok → 開始；case 1、2 都 ok
        cap, logs, calls = _run("drop", gate_s=1)
        txt = "\n".join(logs)
        self.assertGreaterEqual(len(calls), 1, txt[-600:])
        self.assertEqual(cap.done, 2, txt[-600:])
        self.assertTrue(any("重開測試主機後認碟" in x for x in logs))

    def test_case_fail_reboot_and_continue(self):
        # 開始前 ok；case 1 drop（逾時）→ 記 FAIL ＋ 重開主機；case 2 照跑
        cap, logs, calls = _run("drop", gate_s=1, pre=False)
        txt = "\n".join(logs)
        self.assertEqual(cap.done, 2, txt[-600:])
        self.assertEqual(len(calls), 1)                       # 只有 case 1 認不到才重開
        self.assertEqual(cap.gate_fails, [1])
        # 12-04 Test ID 10：主機斷電期間 DUT VIN 也放電到 0 V、再回到這個 case 的電壓
        self.assertTrue(any("主機斷電期間 DUT 也上下電" in x and "回到 3.3 V" in x for x in logs), txt[-800:])
        self.assertTrue(any("PS_ON 重開" in x or "重開測試主機後" in x for x in logs), txt[-600:])

    def test_reboot_failure_reported(self):
        cap, logs, calls = _run("drop", reboot_result=False, gate_s=1, pre=False)
        self.assertTrue(any("繼電器開不起來" in x for x in logs))
        self.assertEqual(cap.done, 2)


if __name__ == "__main__":
    unittest.main()
