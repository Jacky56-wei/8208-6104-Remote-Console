# -*- coding: utf-8 -*-
"""關程式不卡死（2026-12-04 本機：6104B 重連卡在 VISA，按 ✕ 整個畫面卡住，只能工作管理員結束）"""
from __future__ import annotations

import os
import threading
import time
import unittest

from scope_wave_saver import tooldir

tooldir.setup()


@unittest.skipUnless(os.environ.get("DISPLAY") or os.name == "nt", "需要顯示")
class QuitHangTest(unittest.TestCase):
    def test_quit_returns_even_if_close_blocks(self):
        from scope_wave_saver import gui as G
        app = G.WaveSaverUI(demo=True, layout="-", settings="-")
        for _ in range(20):
            app.update()
            time.sleep(0.02)
        block = threading.Event()

        class Stuck:
            def close(self):
                block.wait(30)                       # 像 VISA 卡住
        app.links["stuck"] = Stuck()
        old = G.QUIT_WAIT_S
        G.QUIT_WAIT_S = 0.5
        try:
            t0 = time.time()
            app._quit()
            dt = time.time() - t0
        finally:
            G.QUIT_WAIT_S = old
            block.set()
        self.assertLess(dt, 3.0)
        self.assertTrue(app._quit_hung)


if __name__ == "__main__":
    unittest.main()
