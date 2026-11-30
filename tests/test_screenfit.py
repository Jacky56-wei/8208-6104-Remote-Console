# -*- coding: utf-8 -*-
"""LCD 大小自動偵測（2026-11-30 使用者：「LCD 大小改為自動偵測」）"""
from __future__ import annotations

import os
import tempfile
import unittest

from scope_wave_saver import screenfit as SF


class ScreenFitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self._old = os.environ.get("SCOPE_UI_LAYOUT")
        os.environ["SCOPE_UI_LAYOUT"] = os.path.join(self.tmp.name, "ui_layout.json")
        self.addCleanup(self._restore)

    def _restore(self):
        if self._old is None:
            os.environ.pop("SCOPE_UI_LAYOUT", None)
        else:
            os.environ["SCOPE_UI_LAYOUT"] = self._old

    def test_auto_factor(self):
        self.assertEqual(SF.auto_factor(1920, 1080), 1.0)
        self.assertAlmostEqual(SF.auto_factor(2560, 1440), 1.333, places=3)
        self.assertEqual(SF.auto_factor(3840, 2160), 1.5)                  # 上限 150 %
        self.assertEqual(SF.auto_factor(1366, 768), 0.8)                   # 下限 80 %
        self.assertEqual(SF.auto_factor(2560, 1080), 1.0)                  # 寬螢幕看較小的高

    def test_geometry_follows_screen(self):
        self.assertEqual(SF.geometry(1920, 1080, 1.0), (1920, 1040, 1280, 720))
        w, h, mw, mh = SF.geometry(2560, 1440, 1.333)
        self.assertEqual(w, 2560)
        self.assertLess(h, 1440)
        self.assertEqual((mw, mh), (1280, 720))
        self.assertEqual(SF.geometry(1366, 768, 0.8), (1366, 728, 1280, 720))
        self.assertEqual(SF.geometry(1024, 600, 0.8)[2:], (1024, 560))    # 最小尺寸不超過螢幕

    def test_manual_setting_saved_next_to_layout(self):
        self.assertEqual(SF.load(), "auto")
        SF.save("125")
        self.assertEqual(SF.load(), "125")
        self.assertTrue(os.path.isfile(os.path.join(self.tmp.name, "ui_scale.json")))
        self.assertEqual(SF.factor(1920, 1080), 1.25)
        with self.assertRaises(ValueError):
            SF.save("300")

    def test_apply_sets_tk_scaling(self):
        try:
            import tkinter as tk
            r = tk.Tk()
        except Exception as e:  # noqa: BLE001
            self.skipTest(f"沒有顯示器：{e}")
        try:
            sw, sh = r.winfo_screenwidth(), r.winfo_screenheight()
            f, s, wh = SF.apply(r, "auto")
            self.assertEqual(wh, (sw, sh))
            self.assertEqual(f, SF.auto_factor(sw, sh))
            self.assertAlmostEqual(float(r.tk.call("tk", "scaling")), SF.PT_PER_PX_100 * f, places=3)
            self.assertIn(f"{sw}×{sh}", SF.describe(r))
        finally:
            r.destroy()


if __name__ == "__main__":
    unittest.main()
