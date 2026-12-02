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


class LinuxLinkTest(unittest.TestCase):
    def test_probe_and_link_sim(self):
        import time
        from scope_wave_saver import nvmehost as NH
        info = NH.probe(NH.SimHost())
        self.assertEqual(info, {"hostname": "demo-linux", "kernel": "6.8.0-demo", "user": "root"})
        seen = []

        def on(state, detail, inf, last):
            seen.append(state)

        ln = NH.LinuxLink(lambda: {"host": NH.DEMO_HOST, "port": 22, "user": "root", "password": ""},
                          log=lambda *_: None, on_state=on, sim=True)
        ln.start()
        try:
            for _ in range(40):
                if ln.up:
                    break
                time.sleep(0.05)
            self.assertTrue(ln.up, f"states={seen}")
            self.assertEqual(ln.info.get("hostname"), "demo-linux")
            self.assertIsNotNone(ln.last_check)
        finally:
            ln.stop()
        self.assertEqual(ln.state, "idle")


if __name__ == "__main__":
    unittest.main()
