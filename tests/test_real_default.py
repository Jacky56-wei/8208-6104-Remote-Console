# -*- coding: utf-8 -*-
"""2026-12-02 使用者「8208 6104 連線控制問題」：紀錄全是「模擬示波器」→ 原本預設示範模式，實機沒收到任何指令。
· 預設接實機，--demo 才模擬（--real 舊參數照樣接受）
· VISA 位址（USB 序號）對不上 → 依 *IDN? 自動找同型號；USB 上沒有 → 講清楚要檢查什麼"""
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scope_wave_saver import gui, lecroy, n6705, visa  # noqa: E402


class DefaultMode(unittest.TestCase):
    def _demo_of(self, argv):
        seen = {}

        class Stop(Exception):
            pass

        def fake(demo=True, layout="", **_kw):
            seen["demo"] = demo
            raise Stop
        with mock.patch.object(gui, "WaveSaverUI", fake), mock.patch("scope_wave_saver.screenfit.dpi_aware", lambda: None):
            with self.assertRaises(Stop):
                gui.main(argv)
        return seen["demo"]

    def test_default_is_real(self):
        self.assertFalse(self._demo_of([]))

    def test_demo_flag(self):
        self.assertTrue(self._demo_of(["--demo"]))

    def test_old_real_flag_still_works(self):
        self.assertFalse(self._demo_of(["--real"]))


class FakeInst:
    def __init__(self, idn):
        self.idn, self.timeout, self.chunk_size = idn, 0, 0
        self.read_termination = self.write_termination = ""
        self.sent = []

    def query(self, c):
        return self.idn if c == "*IDN?" else "1"

    def write(self, c):
        self.sent.append(c)

    def close(self):
        pass


class FakeRM:
    def __init__(self, devs):
        self.devs = devs

    def list_resources(self, q="?*::INSTR"):
        return tuple(self.devs)

    def open_resource(self, a):
        if a not in self.devs:
            raise Exception("VI_ERROR_RSRC_NFOUND (-1073807343): Insufficient location information")
        return FakeInst(self.devs[a])


DEVS = {"USB0::0x05FF::0x1023::AAA::0::INSTR": "LECROY,HDO6104B,AAA,9.0",
        "USB0::0x05FF::0x1023::BBB::0::INSTR": "LECROY,WR8208HD,BBB,10.0",
        "USB0::0x2A8D::0x0F02::CCC::0::INSTR": "Keysight Technologies,N6705C,CCC,D.03"}


class AutoFind(unittest.TestCase):
    def setUp(self):
        visa._RM.clear()
        visa._RM["rm"] = FakeRM(DEVS)

    def tearDown(self):
        visa._RM.clear()

    def test_scope_found_by_idn_when_serial_differs(self):
        logs = []
        s = lecroy.LeCroyScope("USB0::0x05FF::0x1023::5003N60268::0::INSTR", "8208HD", log=logs.append)
        self.assertIn("WR8208HD", s.open())
        self.assertEqual(s.addr, "USB0::0x05FF::0x1023::BBB::0::INSTR")
        self.assertTrue(any("自動找到" in x for x in logs), logs)
        s6 = lecroy.LeCroyScope("USB0::0x05FF::0x1023::5108N13350::0::INSTR", "6104B")
        s6.open()
        self.assertEqual(s6.addr, "USB0::0x05FF::0x1023::AAA::0::INSTR")

    def test_psu_found_by_idn(self):
        p = n6705.N6705("USB0::0x2A8D::0x0F02::MY56010271::0::INSTR")
        p.open()
        self.assertEqual(p.addr, "USB0::0x2A8D::0x0F02::CCC::0::INSTR")

    def test_missing_scope_says_what_to_check(self):
        visa._RM["rm"] = FakeRM({k: v for k, v in DEVS.items() if "8208" not in v})
        s = lecroy.LeCroyScope("USB0::0x05FF::0x1023::5003N60268::0::INSTR", "8208HD")
        with self.assertRaises(ConnectionError) as cm:
            s.open()
        self.assertIn("找不到 8208HD", str(cm.exception))

    def test_no_visa_library_message(self):
        visa._RM.clear()
        fake = types.SimpleNamespace(ResourceManager=mock.Mock(side_effect=OSError("no lib")))
        with mock.patch.dict(sys.modules, {"pyvisa": fake}):
            with self.assertRaises(ConnectionError) as cm:
                visa.rm()
        self.assertIn("NI-VISA", str(cm.exception))


if __name__ == "__main__":
    unittest.main()


class PsuChannels(unittest.TestCase):
    """12-02／12-04 實機：N6705C 只有 CH1、CH3 有模組；OUTP? (@2) 不回應 → 每 11 s VISA 逾時、一直斷線重連。
    12-04：SYST:CHAN:LIST? 讀不到 → 以前當成 4 個都有，又回到每 11 s 斷線 → 改成逐一短逾時偵測"""

    class Inst:
        def __init__(self, mods=None, mod_ok=True):
            self.timeout = 10000
            self.mods = {1: "N6762A", 3: "N6762A"} if mods is None else mods
            self.mod_ok, self.asked, self.timeouts, self.cleared = mod_ok, [], [], 0

        def query(self, c):
            self.asked.append(c)
            self.timeouts.append(self.timeout)
            ch = int(c.split("@")[1].rstrip(")")) if "@" in c else 0
            if ch and ch not in self.mods:
                raise TimeoutError("VI_ERROR_TMO")                 # 沒插模組：不回應
            if c.startswith("SYST:CHAN:MOD?"):
                if not self.mod_ok:
                    raise RuntimeError("-113 Undefined header")
                return self.mods[ch]
            return "1" if ch == 3 else "0"

        def clear(self):
            self.cleared += 1

        def write(self, c):
            pass

    class Dev:
        sim = False

        def __init__(self, inst):
            self.inst = inst

        def q(self, c):
            return self.inst.query(c)

    def test_only_installed_channels_polled(self):
        inst = self.Inst()
        d = self.Dev(inst)
        self.assertEqual(n6705.output_states(d), {1: False, 3: True})
        self.assertEqual(n6705.module_models(d), {1: "N6762A", 3: "N6762A"})
        n0 = len(inst.asked)
        n6705.output_states(d)
        self.assertEqual(len(inst.asked) - n0, 2)                       # 之後只問 CH1、CH3
        self.assertNotIn("OUTP? (@2)", inst.asked[n0:])
        self.assertTrue(all(t == n6705.PROBE_MS for t in inst.timeouts[:n0 - 2]))   # 偵測用短逾時
        self.assertEqual(inst.timeout, 10000)                           # 偵測完還原
        self.assertGreaterEqual(inst.cleared, 2)                        # 沒回應的通道清掉卡住的讀取

    def test_mod_query_unsupported_uses_outp(self):
        d = self.Dev(self.Inst(mod_ok=False))
        self.assertEqual(n6705.installed_channels(d), (1, 3))
        self.assertEqual(n6705.module_models(d), {})

    def test_nothing_answers_falls_back_to_all(self):
        self.assertEqual(n6705.installed_channels(self.Dev(self.Inst(mods={}))), (1, 2, 3, 4))


class ArbModeTest(unittest.TestCase):
    """12-04 實機：+309 Cannot initiate, voltage and current in FIXed mode → 下載後要切 VOLT:MODE ARB"""

    def test_download_sets_arb_mode_then_start_ok(self):
        from scope_wave_saver import arbtpl as T
        d = n6705.SimN6705()
        d.open()
        n6705.set_dc(d, 3, 3.3, output=True)                         # 電源手動設過 → VOLT:MODE FIX
        cfg = T.build("SV3", {"vin": "3.3", "t1": "1.65", "dir": "上+下"}, ch=3, idx=0)
        cmds = n6705.download(d, cfg)
        self.assertEqual(cmds[-1], "VOLT:MODE ARB,(@3)")
        self.assertEqual(n6705.start(d, [3])[-1], "*TRG")              # 不再 +309（start 會丟例外）
        self.assertEqual(d.errq, [])

    def test_without_arb_mode_reproduces_309(self):
        from u2core import arbmodule as AM
        from scope_wave_saver import arbtpl as T
        d = n6705.SimN6705()
        d.open()
        cfg = T.build("SV3", {"vin": "3.3", "t1": "1.65", "dir": "上+下"}, ch=3, idx=0)
        AM.download(d, cfg, trig="BUS", check=True)                  # 舊流程：只下 ARB 參數
        with self.assertRaises(RuntimeError) as cm:
            n6705.start(d, [3])
        self.assertIn("+309", str(cm.exception))
