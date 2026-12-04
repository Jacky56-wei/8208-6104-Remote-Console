# -*- coding: utf-8 -*-
"""2026-12-04 實機 Test ID 3 case 1（Ramp up）：輸出原本開在 3.3 V，ARB 前面只有 2 ms 0 V →
VIN 只掉到 2.4 V、CORE 沒掉（DUT 沒斷電），主觸發 C8 VIN 1.65 V 也沒過。
→ ARB 從 0 V 開始、輸出可能還在高電壓時，先下電到 0 V 並停 off_s；Ramp down（停在 0 V）的 case 之後 DUT 沒電，不認碟。"""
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


def _run(cases, nvme=True):
    from scope_wave_saver.capture import Capture
    from scope_wave_saver.lecroy import SimBus, SimScope
    from scope_wave_saver.link import Link
    from scope_wave_saver.n6705 import SimN6705
    bus = SimBus(seed=5)
    links = {r: Link(m, lambda m=m: SimScope("SIM", m, bus=bus), log=lambda *_: None)
             for r, m in (("master", "8208HD"), ("slave", "6104B"))}
    psu = Link("N6705", lambda: SimN6705("SIM", bus=bus), log=lambda *_: None)
    for ln in list(links.values()) + [psu]:
        ln.start()
        assert ln.wait_up(timeout=10)
    psu.call(lambda d: (d.w("VOLT 3.3,(@3)"), d.w("OUTP ON,(@3)")))      # 跟實機一樣：手動先開在 3.3 V
    p = {"vin": "3.3", "t1": "1.65", "dir": "上+下"}
    cfg = dict(count=len(cases), trig_timeout_s=0, base=tempfile.mkdtemp(), prefix="r",
               chans={"8208HD": [(8, "VIN")], "6104B": [(1, "RSTn")]},
               fmt={"png": True, "trc": False, "csv": False, "npz": False}, legend="",
               trig={"src": "C8", "level": 1.65, "slope": "EITHER"}, trig_text="",
               nvme=({"on": True, "sim": True, "host": "sim", "auto": True, "settle_s": "0.1", "timeout_s": "1",
                      "retries": "0", "wait_s": 0.1, "gate": True, "gate_s": 2, "sim_seq": "ok", "pre": False}
                     if nvme else None),
               force_on_miss=True, autoscale_on_miss=False, autoscale={}, html=True,
               arb={"chans": [{"ch": 3, "label": "CH3", "tpl": "SV3", "p": p}], "sweep_mode": "each",
                    "nsweep": len(cases), "cases": list(cases), "end": "off", "off_s": 0.2})
    logs = []
    from scope_wave_saver import capture as CP
    orig = CP.arm_single

    def spy(link, *a, **k):                                   # 記下 arm 的時間點（下電要在 arm 之前）
        logs.append(f"ARM {getattr(link, 'model', '')}")
        return orig(link, *a, **k)
    CP.arm_single = spy
    try:
        cap = Capture(links, cfg, log=logs.append, psu=psu)
        cap.start()
        cap.th.join(timeout=180)
    finally:
        CP.arm_single = orig
    sent = list(psu.dev.sent) if getattr(psu, "dev", None) is not None else []
    for ln in list(links.values()) + [psu]:
        ln.close()
    return cap, logs, sent


@unittest.skipUnless(HAVE_U2, "需要 Autotest_tool u2core（U2_TOOL_DIR）")
class RampDischargeTest(unittest.TestCase):
    def test_levels(self):
        from scope_wave_saver import arbtpl as T
        from scope_wave_saver.capture import _arb_levels
        p = {"vin": "3.3", "t1": "1.65", "dir": "上+下"}
        up = T.build("SV3", p, ch=3, idx=0)
        dn = T.build("SV3", p, ch=3, idx=1)
        self.assertEqual(_arb_levels(up)[:2], (0.0, 3.3))
        self.assertEqual(_arb_levels(dn)[:2], (3.3, 0.0))

    def test_up_discharges_first_and_down_skips_nvme(self):
        cap, logs, sent = _run([0, 1])
        txt = "\n".join(logs)
        self.assertEqual(cap.done, 2, txt[-800:])
        i_dis = next(i for i, x in enumerate(logs) if "ARB 前先下電" in x)
        i_arb1 = next(i for i, x in enumerate(logs) if "第 1 次 N6705 ARB 啟動" in x)
        self.assertLess(i_dis, i_arb1)
        i_arm1 = next(i for i, x in enumerate(logs) if x.startswith("ARM"))
        self.assertLess(i_dis, i_arm1, "下電要在 arm 示波器之前（不然示波器抓到的是放電）")
        self.assertTrue(any(x.startswith("✓ 第 1") and "強制擷取" not in x for x in logs), txt[-800:])   # ramp 有觸發
        self.assertIn("停 0.2 s", logs[i_dis])
        self.assertEqual(sum("ARB 前先下電" in x for x in logs), 1)          # case 2（Ramp down）從 VIN 開始，不用下電
        self.assertTrue(any("第 2 次 ARB 結束在 0 V" in x and "不認碟" in x for x in logs), txt[-800:])
        self.assertFalse(any("認盤（第 2 次" in x for x in logs))
        self.assertTrue(any("認盤（第 1 次" in x for x in logs))
        if sent:
            k = max(i for i, c in enumerate(sent) if c.startswith("VOLT 0,(@3)"))
            self.assertLess(k, sent.index("*TRG"))

    def test_up_after_down_no_extra_discharge(self):
        cap, logs, _sent = _run([1, 0, 1], nvme=False)        # down → up → down
        self.assertEqual(cap.done, 3)
        self.assertEqual(sum("ARB 前先下電" in x for x in logs), 0)           # up 前一個 case 已停在 0 V


if __name__ == "__main__":
    unittest.main()
