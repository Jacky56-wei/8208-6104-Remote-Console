# -*- coding: utf-8 -*-
"""自動認碟（nvmehost）一行顯示、Linux 連線；版面設定 v3 重設。"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


class LayoutMigrateTest(unittest.TestCase):
    def test_old_layout_reset_to_v3(self):
        """12-02 簡化版：卡片全換了 → 舊版面（v1／v2）的順序、收合、分隔條不沿用"""
        import json
        import tempfile
        from scope_wave_saver.foldui import LayoutStore, LAYOUT_VERSION
        self.assertEqual(LAYOUT_VERSION, 3)
        fd, path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"version": 2, "collapsed": {"arb": True}, "order": {"left": ["trig", "spec", "arb"]},
                           "sash": {"left_right": 900}, "weights": {"right": {"shots": 1.0}}}, f)
            st = LayoutStore(path)
            self.assertEqual(st.data["version"], 3)
            self.assertEqual(st.order("left", ["arb", "trig", "nvme_cfg"]), ["arb", "trig", "nvme_cfg"])
            self.assertFalse(st.collapsed("arb"))
            self.assertIsNone(st.sash("left_right"))
            with open(path, encoding="utf-8") as f:
                self.assertEqual(json.load(f)["version"], 3)
        finally:
            os.remove(path)


class NvmeLineTest(unittest.TestCase):
    def test_fmt_link_and_one_line(self):
        from scope_wave_saver import nvmehost as NH
        self.assertEqual(NH.fmt_link("32GT/s x4"), "Gen5 x4")
        self.assertEqual(NH.fmt_link("16 GT/s x4"), "Gen4 x4")
        self.assertEqual(NH.fmt_link("8GT/s Width x8"), "Gen3 x8")
        d = NH.SIM_DRIVES[0]
        self.assertEqual(
            NH.drive_line(d),
            "nvme0n1 ｜ DEMO SSD 3840GB ｜ SIM-NVME-0001 ｜ 3.84 TB ｜ 1.00 ｜ Gen5 x4 ｜ PASS",
        )
        text, tip, vd = NH.homepage_line(NH.SIM_DRIVES)
        self.assertEqual(vd, "PASS")
        self.assertIn("nvme0n1", text)
        text, _t, vd = NH.homepage_line([])
        self.assertEqual((text, vd), ("NVMe：未認到碟", "FAIL"))
        two = NH.SIM_DRIVES + [{**d, "dev": "/dev/nvme1n1", "serial": "SIM-2"}]
        text, tip, vd = NH.homepage_line(two)
        self.assertTrue(text.startswith("2 顆"))
        self.assertIn("nvme1n1", tip)
        self.assertEqual(vd, "PASS")


class _FakeAgent:
    """假的測試主機 agent（plp5.agent.AgentHost 介面：run() → CmdResult、is_windows()）"""

    def __init__(self, windows=True):
        self.win, self.sent = windows, []

    def is_windows(self):
        return self.win

    def run(self, cmd, timeout=60):
        import json
        from types import SimpleNamespace as NS
        self.sent.append(cmd)
        if cmd == "@rescan":
            out = "scan-devices rc=0\n@@ nvme0 0000:01:00.0 SN123 DEMO SSD\n"
        elif cmd.startswith("nvme list"):
            out = json.dumps({"Devices": [{"NameSpace": 1, "DevicePath": "/dev/nvme0n1", "Firmware": "1.0",
                                           "ModelNumber": "DEMO SSD", "SerialNumber": "SN123",
                                           "PhysicalSize": 3840755982336,
                                           "WindowsPath": "\\\\.\\PhysicalDrive1"}]})
        elif cmd == "@nvme_link":
            out = "nvme0 (\\\\.\\PhysicalDrive1, 0000:01:00.0): 32GT/s x4（最大 32GT/s x4）\n"
        elif cmd.startswith("nvme smart-log"):
            out = json.dumps({"critical_warning": 0})
        else:
            out = ""
        return NS(rc=0, out=out)


class _FakeLink:
    def __init__(self, h):
        self.h = h

    def host(self):
        return self.h


class W2AgentTest(unittest.TestCase):
    """2026-12-02 使用者：「這裡用 w2agent」「OS 自動連線」→ 認碟走 u2core.pclink 的測試主機 agent"""

    def test_windows_rescan_list_smart(self):
        from scope_wave_saver import nvmehost as NH
        ag = _FakeAgent(windows=True)
        h = NH.agent_host(_FakeLink(ag))
        self.assertTrue(h.is_windows)
        rows, note = NH.rescan_and_list(h, wait_s=0)
        NH.attach_smart(h, rows)
        self.assertEqual(len(rows), 1)
        d = rows[0]
        self.assertEqual((d["dev"], d["serial"], d["bdf"], d["link"]), ("/dev/nvme0n1", "SN123", "0000:01:00.0", "32GT/s x4"))
        self.assertEqual(d["smart_cw"], 0)
        self.assertIn("@rescan", ag.sent)
        self.assertFalse(any("/sys/bus/pci" in c or "sudo" in c for c in ag.sent), ag.sent)   # Windows 不送 Linux 指令

    def test_linux_uses_sysfs_rescan(self):
        from scope_wave_saver import nvmehost as NH
        ag = _FakeAgent(windows=False)
        h = NH.agent_host(_FakeLink(ag))
        NH.rescan(h, wait_s=0)
        self.assertIn(NH.RESCAN_CMD, ag.sent)

    def test_not_connected_is_chinese_error(self):
        from scope_wave_saver import nvmehost as NH

        class Down:
            def host(self):
                raise RuntimeError("u2agent 未連線")
        with self.assertRaises(NH.NvmeError) as cm:
            NH.agent_host(Down())
        self.assertIn("測試主機沒有連線", str(cm.exception))
        with self.assertRaises(NH.NvmeError):
            NH.agent_host(None)

    def test_agent_error_text_raises(self):
        from types import SimpleNamespace as NS
        from scope_wave_saver import nvmehost as NH

        class Bad(_FakeAgent):
            def run(self, cmd, timeout=60):
                return NS(rc=-1, out="AGENT: 連線中斷")
        with self.assertRaises(NH.NvmeError):
            NH.agent_host(_FakeLink(Bad())).run("@rescan")

    def test_parse_win_link(self):
        from scope_wave_saver import nvmehost as NH
        got = NH.parse_win_link("nvme1 (\\\\.\\PhysicalDrive2, -): 未取得（最大 未取得）")
        self.assertEqual(got, {"nvme1": ("", "")})


class MplFontTest(unittest.TestCase):
    """12-02 Windows 實機 cmd 一直跳 findfont 警告 → 只用已安裝字型"""

    def test_only_installed_fonts(self):
        from matplotlib import font_manager as fm
        from scope_wave_saver import mplfont
        have = {f.name for f in fm.fontManager.ttflist}
        fam = mplfont.families()
        self.assertTrue(fam)
        self.assertTrue(all(n in have for n in fam), fam)
        import logging
        self.assertGreaterEqual(logging.getLogger("matplotlib.font_manager").level, logging.ERROR)


class PsDcTest(unittest.TestCase):
    """電源手動（2026-12-02：CH3 不帶電壓，人工設定，預設 0 V）"""

    def test_set_dc_cmds_and_readback(self):
        from scope_wave_saver import n6705 as N
        d = N.SimN6705()
        d.open()
        rb = N.set_dc(d, 3, 5.0, 2.0, True)
        self.assertEqual(d.sent, ["ABOR:TRAN (@3)", "VOLT:MODE FIX,(@3)", "VOLT 5,(@3)", "CURR 2,(@3)", "OUTP ON,(@3)"])
        self.assertAlmostEqual(rb, 5.0)
        d.sent.clear()
        rb = N.set_dc(d, 3, 0, None, False)
        self.assertEqual(d.sent[-1], "OUTP OFF,(@3)")
        self.assertAlmostEqual(rb, 0.0)
        with self.assertRaises(ValueError):
            N.set_dc(d, 3, -1)


if __name__ == "__main__":
    unittest.main()
