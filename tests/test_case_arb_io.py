# -*- coding: utf-8 -*-
"""每個 test case 的 ARB 匯出／匯入（arbtpl 覆寫）＋ ④ 碟機資訊（nvmehost.info_rows）"""
from __future__ import annotations

import os
import tempfile
import unittest

from scope_wave_saver import tooldir

tooldir.setup()


class CaseArbIoTest(unittest.TestCase):
    def setUp(self):
        from scope_wave_saver import arbtpl as T
        from u2core import arbmodule as AM
        self.T, self.AM = T, AM
        self.p = {k: d for k, _lab, d, *_r in T.FIELDS["SV11"]}

    def test_name_roundtrip(self):
        T = self.T
        n = T.case_csv_name("SV11", 3)
        self.assertEqual(n, "TestID11_Case03.csv")
        self.assertEqual(T.case_no_from_name("/x/" + n), 3)
        self.assertEqual(T.case_no_from_name("my case-12 v2.csv"), 12)
        self.assertIsNone(T.case_no_from_name("abc.csv"))

    def test_override_applies_only_that_case(self):
        T, AM = self.T, self.AM
        rows = T.case_rows("SV11", self.p)
        self.assertGreaterEqual(len(rows), 2)
        self.assertEqual(len(rows[0]), 6)
        self.assertFalse(any(r[5] for r in rows))
        d = tempfile.mkdtemp()
        f = os.path.join(d, T.case_csv_name("SV11", rows[1][1]))
        c = T.build("SV11", self.p, ch=3, idx=1)
        c.shape = "UDEF"
        c.steps = [[1.0, 0.002], [2.0, 0.003], [0.0, 0.004]]
        AM.export_csv(c, f)
        ci, _w = AM.import_csv(f, base=T.build("SV11", self.p, ch=3, idx=1))
        p2 = dict(self.p, override={"1": ci.to_dict()})
        self.assertAlmostEqual(AM.duration(T.build("SV11", p2, ch=3, idx=1)), 0.009, places=4)
        self.assertEqual(AM.duration(T.build("SV11", p2, ch=3, idx=0)), AM.duration(T.build("SV11", self.p, ch=3, idx=0)))
        rows2 = T.case_rows("SV11", p2)
        self.assertEqual([r[5] for r in rows2][:2], [False, True])
        self.assertIn("edited", T.describe("SV11", p2, 1))
        self.assertNotIn("edited", T.describe("SV11", p2, 0))


class NvmeInfoTest(unittest.TestCase):
    def test_info_rows(self):
        from scope_wave_saver import nvmehost as NH
        rows = [{"dev": "/dev/nvme0n1", "model": "M", "serial": "S1", "fw": "1.0", "capacity": "3.84 TB",
                 "bdf": "0000:01:00.0", "link": "16GT/s x4"}]
        segs = NH.info_rows(rows, {"result": "OK", "baseline": "Gen4 x4"})
        k = dict(segs[0])
        self.assertEqual(k["判定"], "OK（基準 Gen4 x4）")
        self.assertEqual(k["Link"], "Gen4 x4（16GT/s x4）")
        self.assertEqual(k["序號"], "S1")
        self.assertEqual(NH.info_rows([]), [])

    def test_host_os(self):
        from scope_wave_saver import nvmehost as NH

        class Win:
            is_windows = True

            def run(self, cmd, timeout=30):
                assert cmd == "@sysinfo"
                return 0, ("@@SI:board_vendor\nDell Inc.\n@@SI:board_name\n0XR8DY\n@@SI:bios_version\n1.2\n"
                           "@@SI:cpu\nXeon\n@@SI:os\nMicrosoft Windows 11 Pro 24H2\n@@SI:kernel\n10.0.26100.1\n"
                           "@@SI:root\nC:\n@@SI:nvme\n@@SI:end\n"), ""

        class Lin:
            is_windows = False

            def run(self, cmd, timeout=30):
                return 0, "host=h1\nos=Ubuntu 24.04.1 LTS\nkernel=6.8.0-45-generic\ncpu=EPYC\nboard= \n", ""
        w = NH.host_os(Win())
        self.assertEqual(w["os"], "Microsoft Windows 11 Pro 24H2")
        self.assertEqual(w["board"], "Dell Inc. 0XR8DY")
        lx = NH.host_os(Lin())
        self.assertEqual(lx["os"], "Ubuntu 24.04.1 LTS")
        self.assertNotIn("board", lx)
        self.assertEqual(dict(NH.os_rows(lx))["版本／核心"], "6.8.0-45-generic")
        self.assertEqual(NH.host_os(NH.SimHost())["os"], NH.SIM_OS["os"])


class ModuleModelTest(unittest.TestCase):
    def test_module_models(self):
        from scope_wave_saver import n6705 as N

        class Dev:
            sim = False
            inst = None

            def __init__(self):
                self.sent = []

            def q(self, c):
                self.sent.append(c)
                if c == "SYST:CHAN:MOD? (@1)":
                    return '"N6762A"'
                if c == "SYST:CHAN:MOD? (@3)":
                    return "N6731B"
                raise TimeoutError("VI_ERROR_TMO")
        d = Dev()
        self.assertEqual(N.module_models(d), {1: "N6762A", 3: "N6731B"})
        self.assertIn("SYST:CHAN:MOD? (@3)", d.sent)
        n = len(d.sent)
        N.module_models(d)
        self.assertEqual(len(d.sent), n)                       # 同一次連線只問一次
        s = N.SimN6705()
        s.open()
        self.assertEqual(N.module_models(s), N.SIM_MODS)


if __name__ == "__main__":
    unittest.main()
