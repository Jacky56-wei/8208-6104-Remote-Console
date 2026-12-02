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

        def fake(demo=True, layout=""):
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
