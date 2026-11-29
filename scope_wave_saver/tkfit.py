# -*- coding: utf-8 -*-
"""文字不被截斷的共用小工具（2026-11-28 使用者：「檢查 UI 文字是否有不完整顯示」）。

* FitTree      ttk.Treeview：每次 insert / item / delete 後（after_idle）依表頭與內容字寬自動調欄寬，
                欄寬不會被壓到比內容窄（minwidth = 內容寬）；表比框寬 → 用水平捲軸看，不再把字切掉。
* scrolled()   把 FitTree 包進一個框：右邊垂直、下面水平捲軸（不需要時自動隱藏）。
* autowrap()   說明文字 Label 的 wraplength 跟著父框寬度走（原本寫死 780／900，框比較窄就被切）。
"""
from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

PAD = 18          # 欄寬 = 字寬 + PAD（左右留白＋排序箭頭）
MAX_W = 1200      # 單欄上限（再長用水平捲軸看）
SCAN_ROWS = 400   # 最多量前幾列


def _font(widget, style_name, fallback):
    try:
        fn = ttk.Style(widget).lookup(style_name, "font")
        if fn:
            return tkfont.Font(root=widget, font=fn)
    except tk.TclError:
        pass
    return tkfont.nametofont(fallback)


class FitTree(ttk.Treeview):
    """會自己調欄寬的 Treeview。fit_max：單欄上限（px）；fit_min：{col: 最小寬}"""

    def __init__(self, master=None, fit_max=MAX_W, fit_min=None, **kw):
        super().__init__(master, **kw)
        self.fit_max = int(fit_max)
        self.fit_min = dict(fit_min or {})
        self._fit_job = None
        self.bind("<<FitTree>>", lambda _e: self.fit(), add="+")
        self.after_idle(self.fit)

    def _schedule(self):
        if self._fit_job is None:
            try:
                self._fit_job = self.after_idle(self._do_fit)
            except tk.TclError:
                self._fit_job = None

    def _do_fit(self):
        self._fit_job = None
        self.fit()

    def insert(self, *a, **kw):
        r = super().insert(*a, **kw)
        self._schedule()
        return r

    def item(self, item, option=None, **kw):
        r = super().item(item, option, **kw)
        if kw:
            self._schedule()
        return r

    def set(self, item, column=None, value=None):
        r = super().set(item, column, value)
        if value is not None:
            self._schedule()
        return r

    def delete(self, *items):
        r = super().delete(*items)
        self._schedule()
        return r

    def heading(self, column, option=None, **kw):
        r = super().heading(column, option, **kw)
        if "text" in kw:
            self._schedule()
        return r

    def fit(self):
        try:
            cols = list(self.cget("columns") or ())
            show = str(self.cget("show"))
        except tk.TclError:
            return
        hf = _font(self, "Treeview.Heading", "TkHeadingFont")
        bf = _font(self, "Treeview", "TkDefaultFont")
        need = {}
        allc = (["#0"] if "tree" in show else []) + cols
        for c in allc:
            t = str(super().heading(c, "text") or "")
            need[c] = max((hf.measure(x) for x in t.split("\n")), default=0) if "headings" in show else 0
        n = 0
        stack = list(self.get_children(""))
        while stack and n < SCAN_ROWS:
            iid = stack.pop(0)
            n += 1
            vals = super().item(iid, "values") or ()
            if "#0" in need:
                tx = str(super().item(iid, "text") or "")
                depth = 0
                p = self.parent(iid)
                while p:
                    depth += 1
                    p = self.parent(p)
                need["#0"] = max(need["#0"], bf.measure(tx) + 20 * (depth + 1))
            for i, c in enumerate(cols):
                if i < len(vals):
                    s = str(vals[i])
                    if s:
                        need[c] = max(need[c], max(bf.measure(x) for x in s.split("\n")))
            stack.extend(self.get_children(iid))
        for c, w in need.items():
            w = min(max(w + PAD, int(self.fit_min.get(c, 0)), 24), self.fit_max)
            try:
                super().column(c, width=w, minwidth=w)
            except tk.TclError:
                pass


def _autohide(sb, orient):
    def setter(lo, hi):
        lo, hi = float(lo), float(hi)
        if lo <= 0.0 and hi >= 1.0:
            sb.grid_remove()
        else:
            sb.grid()
        sb.set(lo, hi)
    return setter


def scrolled(master, vbar=True, **kw):
    """→ (frame, FitTree)：呼叫端 pack／grid 這個 frame。水平捲軸不需要時自動隱藏。"""
    box = ttk.Frame(master)
    tv = FitTree(box, **kw)
    tv.grid(row=0, column=0, sticky="nsew")
    hsb = ttk.Scrollbar(box, orient="horizontal", command=tv.xview)
    hsb.grid(row=1, column=0, sticky="ew")
    tv.configure(xscrollcommand=_autohide(hsb, "h"))
    if vbar:
        vsb = ttk.Scrollbar(box, orient="vertical", command=tv.yview)
        vsb.grid(row=0, column=1, sticky="ns")
        tv.configure(yscrollcommand=_autohide(vsb, "v"))
    box.rowconfigure(0, weight=1)
    box.columnconfigure(0, weight=1)
    return box, tv


def autowrap(label, pad=12, minimum=120, ref=None, siblings=False):
    """label 的 wraplength 跟著 ref（預設父框）寬度。回傳 label。
    siblings=True：扣掉同一列其他元件的寬度（label 跟按鈕排同一列時用）。
    不要拿 label 自己當 ref：label 寬 ↔ 換行互相影響，會一直重排（11-29 實測示範模式卡住）。"""
    ref = ref or label.master

    def on(_e=None):
        try:
            w = ref.winfo_width()
            if siblings:
                w -= sum(c.winfo_reqwidth() + 12 for c in label.master.winfo_children()
                         if c is not label and c.winfo_manager())
        except tk.TclError:
            return
        if w > 1:
            v = max(minimum, w - pad)
            try:
                cur = int(float(str(label.cget("wraplength")) or 0))
            except (tk.TclError, ValueError):
                cur = -1
            if cur != v:                         # 值一樣不要重設（重設會再觸發 <Configure> → 無限重排）
                label.configure(wraplength=v)
    ref.bind("<Configure>", on, add="+")
    label.after_idle(on)
    return label


def autowrap_all(root, threshold=300):
    """root 底下所有寫死 wraplength（≥ threshold px）的 Label → 改成跟父框寬度走。回傳處理的數量。"""
    n = 0
    stack = [root]
    while stack:
        w = stack.pop()
        try:
            stack.extend(w.winfo_children())
            if w.winfo_class() not in ("Label", "TLabel") or getattr(w, "_tf_auto", False):
                continue
            wl = w.cget("wraplength")
            wl = int(float(str(wl))) if str(wl).strip() not in ("", "0") else 0
        except (tk.TclError, ValueError):
            continue
        if wl >= threshold:
            w._tf_auto = True
            autowrap(w)
            n += 1
    return n


def fig_margins(fig, bottom_px=46, top_px=30, **frac):
    """subplots_adjust 用比例，畫布變矮時 x 軸標籤／標題會被切掉 → 底／頂至少留固定像素。
    frac = 原本的 left/right/top/bottom/hspace…；畫布改大小時（resize_event）自動重算。"""
    fig._tf_frac = dict(frac)
    fig._tf_px = (bottom_px, top_px)

    def apply(_e=None):
        f = dict(getattr(fig, "_tf_frac", {}))
        bpx, tpx = getattr(fig, "_tf_px", (bottom_px, top_px))
        h = max(1.0, fig.get_figheight() * fig.dpi)
        f["bottom"] = min(0.45, max(f.get("bottom", fig.subplotpars.bottom), bpx / h))
        if tpx:
            f["top"] = max(f["bottom"] + 0.1, min(f.get("top", fig.subplotpars.top), 1 - tpx / h))
        try:
            fig.subplots_adjust(**f)
        except ValueError:
            pass
        if _e is not None:
            try:
                fig.canvas.draw_idle()
            except Exception:  # noqa: BLE001
                pass
    if not getattr(fig, "_tf_hooked", False) and getattr(fig, "canvas", None) is not None:
        try:
            fig.canvas.mpl_connect("resize_event", apply)
            fig._tf_hooked = True
        except Exception:  # noqa: BLE001
            pass
    apply()
