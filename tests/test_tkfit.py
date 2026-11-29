# -*- coding: utf-8 -*-
"""文字不被截斷（2026-11-28 使用者：「檢查 UI 文字是否有不完整顯示」）：FitTree 欄寬、autowrap、fig_margins。
沒有顯示器（無 DISPLAY）→ 跳過 Tk 部分。"""
from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont
import unittest

from scope_wave_saver import tkfit as TF


def _root():
    try:
        r = tk.Tk()
    except tk.TclError:
        return None
    r.withdraw()
    return r


class FitTreeTest(unittest.TestCase):
    def setUp(self):
        self.r = _root()
        if self.r is None:
            self.skipTest("沒有顯示器")

    def tearDown(self):
        self.r.destroy()

    def test_columns_fit_content_and_scroll(self):
        box, tv = TF.scrolled(self.r, columns=("a", "b"), show="headings", height=3)
        tv.heading("a", text="通道")
        tv.heading("b", text="來源")
        tv.column("a", width=40)
        tv.column("b", width=40)
        long = "designspec.RSTN_RELEASE_TXT：最後一顆 DC/DC 之後放開"
        tv.insert("", "end", values=("VIN（公開輸入）", long))
        self.r.update()
        tv.fit()
        bf = tkfont.nametofont("TkDefaultFont")
        self.assertGreaterEqual(int(tv.column("b", "width")), bf.measure(long))
        self.assertEqual(int(tv.column("b", "minwidth")), int(tv.column("b", "width")))   # 不會被壓窄
        self.assertGreaterEqual(int(tv.column("a", "width")), bf.measure("VIN（公開輸入）"))

    def test_cap(self):
        _box, tv = TF.scrolled(self.r, columns=("a",), show="headings", fit_max=200)
        tv.insert("", "end", values=("x" * 400,))
        tv.fit()
        self.assertEqual(int(tv.column("a", "width")), 200)

    def test_autowrap_follows_parent(self):
        f = tk.Frame(self.r, width=300, height=50)
        f.pack_propagate(False)
        f.pack()
        lb = tk.Label(f, text="很長的說明 " * 40, wraplength=900, justify="left")
        lb.pack(anchor="w")
        self.assertEqual(TF.autowrap_all(self.r), 1)
        self.r.deiconify()
        self.r.update()
        f.event_generate("<Configure>")
        self.r.update()
        self.assertLessEqual(int(lb.cget("wraplength")), 300)


    def test_autowrap_siblings_settles(self):
        """label 跟按鈕同一列：換行寬度扣掉按鈕，而且不會一直重排（11-29 示範模式卡住的回歸測試）"""
        import time
        self.r.deiconify()
        self.r.geometry("500x120")
        f = tk.Frame(self.r)
        f.pack(fill="x")
        tk.Button(f, text="⟳ 用目前設定重算").pack(side="right")
        lb = tk.Label(f, text="#1 上電順序：VIN → VBUS → CORE → DDRVPP → BUSPG → GPIO → DDRIO → PHYIO " * 2, justify="left")
        lb.pack(side="left")
        TF.autowrap(lb, pad=16, minimum=80, siblings=True)
        n = {"c": 0}
        self.r.bind_all("<Configure>", lambda e: n.__setitem__("c", n["c"] + 1), add="+")
        t0 = time.time()
        while time.time() - t0 < 1.0:
            self.r.update()
        c0, t0 = n["c"], time.time()
        while time.time() - t0 < 1.0:
            self.r.update()
        self.assertLessEqual(n["c"] - c0, 2)
        self.assertLess(int(lb.cget("wraplength")), 500)


class FigMarginsTest(unittest.TestCase):
    def test_bottom_px(self):
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
        fig = Figure(figsize=(8, 2), dpi=100)
        FigureCanvasAgg(fig)
        fig.add_subplot(111)
        TF.fig_margins(fig, bottom_px=46, top_px=30, bottom=0.05, top=0.96)
        self.assertAlmostEqual(fig.subplotpars.bottom, 46 / 200)
        self.assertAlmostEqual(fig.subplotpars.top, 1 - 30 / 200)
        fig.set_size_inches(8, 8)
        TF.fig_margins(fig, bottom_px=46, top_px=30, bottom=0.05, top=0.96)
        self.assertAlmostEqual(fig.subplotpars.bottom, 0.0575)     # 高畫布 → 46 px 比 5 % 大一點


if __name__ == "__main__":
    unittest.main()
