# -*- coding: utf-8 -*-
"""波形檢視（PC 用擷取下來的 raw data 畫，自動縮放到正確的觀察區域）。

2026-12-02 使用者：「這個 UI 要把整個 waveform 放至整個頁面，正確觀察區域（auto scale）」
「WR8208 那支 GitHub 程式有這個波形呈現功能」→ 參考 WR8208_remote 的「波形檢視 Viewer」：
示波器深色螢幕、所有通道一起看、全部顯示（Fit）、滾輪縮放、拖曳平移、概覽條。這裡用 Tk＋matplotlib：

  · 分軌（預設）：每個通道一條軌、各自自動縮放（12 V 的 VIN 跟 0.84 V 的 CORE 都填滿自己那條），左邊標名稱與範圍
  · 疊圖：真實電壓同一個 Y 軸（自動縮放到看得到的資料）
  · 時間軸：「⌖ 觀察區」= 自動找所有通道開始變化 → 最後變化的區間，前後留 25 %（預設，每次擷取自動套）；
    「全部」= 整段；滾輪 = 以游標為中心縮放時間；左鍵拖曳 = 平移；雙擊 = 回到觀察區
  · 下方概覽條：整段波形＋目前視窗框
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import numpy as np

COLORS = ("#F2C744", "#E0457B", "#18A0FB", "#3BB273", "#B07CFF", "#FF8A3D", "#67DAD5", "#FFFFFF",
          "#FFD966", "#FF6FA5", "#7FD1FF", "#9BE38B")
BG = "#000000"
GRID = "#2B2B2B"
FG = "#C9D1D9"
MAX_PTS = 3000


def decimate(t, y, n=MAX_PTS):
    """min/max 抽點（保留突波），最多 n 點"""
    t = np.asarray(t, float)
    y = np.asarray(y, float)
    if len(t) <= n:
        return t, y
    k = int(np.ceil(len(t) / (n // 2)))
    m = (len(t) // k) * k
    tt, yy = t[:m].reshape(-1, k), y[:m].reshape(-1, k)
    r = np.arange(len(yy))
    i1, i2 = np.minimum(yy.argmin(1), yy.argmax(1)), np.maximum(yy.argmin(1), yy.argmax(1))
    return np.column_stack([tt[r, i1], tt[r, i2]]).ravel(), np.column_stack([yy[r, i1], yy[r, i2]]).ravel()


def _movavg(y, n):
    if n < 2 or len(y) < 2 * n:
        return y
    yp = np.pad(y, (n // 2, n - 1 - n // 2), mode="edge")
    from .sequencing import movavg_valid
    return movavg_valid(yp, n)


def change_span(t, y):
    """這個通道「開始變化 → 最後變化」的時間 (t0, t1)；整段沒有明顯變化 → None"""
    t = np.asarray(t, float)
    y = np.asarray(y, float)
    n = len(y)
    if n < 20:
        return None
    ys = _movavg(y, max(3, n // 200))
    lo, hi = np.percentile(ys, 1), np.percentile(ys, 99)
    rng = hi - lo
    if rng <= max(0.05 * max(abs(hi), abs(lo)), 0.02):
        return None
    k = max(3, n // 50)
    a, b = float(np.median(ys[:k])), float(np.median(ys[-k:]))
    thr = 0.1 * rng
    off_a = np.where(np.abs(ys - a) > thr)[0]
    off_b = np.where(np.abs(ys - b) > thr)[0]
    if not len(off_a) or not len(off_b):
        return None
    return float(t[off_a[0]]), float(t[off_b[-1]])


def observe_window(waves, pad=0.25):
    """所有通道的變化區間聯集，前後各留 pad（至少整段 2 %）→ (t0, t1)；都沒變化 → 整段"""
    full = full_window(waves)
    if full is None:
        return None
    spans = [s for s in (change_span(t, y) for t, y in waves.values()) if s is not None]
    if not spans:
        return full
    t0, t1 = min(s[0] for s in spans), max(s[1] for s in spans)
    w = max(t1 - t0, (full[1] - full[0]) * 0.02)
    t0, t1 = t0 - pad * w, t1 + pad * w
    return max(full[0], t0), min(full[1], t1)


def full_window(waves):
    ts = [np.asarray(t, float) for t, _y in waves.values() if len(t)]
    if not ts:
        return None
    return float(min(x[0] for x in ts)), float(max(x[-1] for x in ts))


def _fmt_v(v, span):
    """軌道範圍標示：接近 0（< 範圍 2 %）寫 0；其餘 3 位有效數字"""
    return "0" if abs(v) < abs(span) * 0.02 else f"{v:.3g}"


def _fmt_t(s):
    a = abs(s)
    if a >= 1:
        return f"{s:.3g} s"
    if a >= 1e-3:
        return f"{s * 1e3:.3g} ms"
    if a >= 1e-6:
        return f"{s * 1e6:.3g} µs"
    return f"{s * 1e9:.3g} ns"


class WaveView(ttk.Frame):
    """set_waves(traces, title)：traces = [(label, unit, t, y)]（依顯示順序）"""

    def __init__(self, master, fam="Microsoft JhengHei UI", tip=None, **kw):
        super().__init__(master, **kw)
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        from matplotlib.figure import Figure
        from .mplfont import families
        self.fam = families(prefer=fam)
        self.traces = []
        self.win = None
        self.mode = tk.StringVar(self, value="分軌")
        tb = ttk.Frame(self)
        tb.pack(fill="x")
        self.btn_obs = ttk.Button(tb, text="⌖ 觀察區", style="U.Small.TButton", command=self.observe)
        self.btn_obs.pack(side="left")
        self.btn_fit = ttk.Button(tb, text="全部", style="U.Small.TButton", command=self.fit)
        self.btn_fit.pack(side="left", padx=4)
        for m in ("分軌", "疊圖"):
            ttk.Radiobutton(tb, text=m, value=m, variable=self.mode, command=self.redraw).pack(side="left", padx=(8, 0))
        self.v_info = tk.StringVar(self, value="擷取後顯示波形（PC 用 raw data 畫、自動縮放）")
        self.lb_info = ttk.Label(tb, textvariable=self.v_info, style="U.Muted.TLabel", justify="left")
        self.lb_info.pack(side="left", padx=10)
        from .tkfit import autowrap
        autowrap(self.lb_info, pad=16, minimum=80, siblings=True)          # 窄的時候換行，不切字
        if tip is not None:
            tip(self.lb_info, "滾輪 = 以游標為中心縮放時間；左鍵拖曳 = 平移；雙擊 = 回到觀察區；點下方概覽條 = 跳到那裡")
            tip(self.btn_obs, "自動找所有通道開始變化 → 最後變化的區間，前後留 25 %（每次擷取自動套用）；雙擊波形也是")
            tip(self.btn_fit, "整段（示波器擷取的全部時間）")
        self.fig = Figure(figsize=(6, 4), dpi=96, facecolor=BG)
        self.ax = self.fig.add_axes([0.0, 0.0, 1.0, 1.0])
        self.ov = self.fig.add_axes([0.0, 0.0, 1.0, 0.1])
        self.cv = FigureCanvasTkAgg(self.fig, self)
        w = self.cv.get_tk_widget()
        w.configure(bg=BG, highlightthickness=0)
        w.pack(fill="both", expand=True)
        w.bind("<Configure>", lambda _e: self._later(), add="+")         # add：保留 FigureCanvasTkAgg 自己的 resize
        self.cv.mpl_connect("scroll_event", self._on_scroll)
        self.cv.mpl_connect("button_press_event", self._on_press)
        self.cv.mpl_connect("motion_notify_event", self._on_motion)
        self.cv.mpl_connect("button_release_event", lambda _e: setattr(self, "_drag", None))
        self._drag = None
        self._job = None
        self.redraw()

    # ---- 資料
    def set_waves(self, traces, title=""):
        self.traces = [(lb, u, *decimate(t, y, 20000)) for lb, u, t, y in traces if t is not None and len(t)]
        self.title = title
        self.observe()

    def _waves(self):
        return {i: (t, y) for i, (_lb, _u, t, y) in enumerate(self.traces)}

    def observe(self):
        self.win = observe_window(self._waves())
        self.redraw()

    def fit(self):
        self.win = full_window(self._waves())
        self.redraw()

    # ---- 畫
    def redraw(self):
        ax, ov = self.ax, self.ov
        try:
            wpx, hpx = max(self.cv.get_tk_widget().winfo_width(), 50), max(self.cv.get_tk_widget().winfo_height(), 50)
        except tk.TclError:
            return
        ax.clear()
        ov.clear()
        for a in (ax, ov):
            a.set_facecolor(BG)
            for s in a.spines.values():
                s.set_color("#444444")
            a.tick_params(colors=FG, labelsize=7)
        # 版面（像素 → 比例）：左邊標籤 120 px、下面時間刻度 22 px＋概覽 46 px
        lp, bp, ovh = 118 / wpx, 26 / hpx, 44 / hpx
        ax.set_position([lp, bp + ovh + 6 / hpx, 1 - lp - 6 / wpx, 1 - bp - ovh - 12 / hpx])
        ov.set_position([lp, 4 / hpx, 1 - lp - 6 / wpx, ovh - 4 / hpx])
        if not self.traces or self.win is None:
            ax.set_xticks([])
            ax.set_yticks([])
            ov.set_visible(False)
            ax.text(0.5, 0.5, "擷取後這裡顯示兩台示波器的波形\n（整頁、自動縮放到觀察區）", color="#8C959F", ha="center",
                    va="center", transform=ax.transAxes, family=self.fam, fontsize=11)
            self.cv.draw_idle()
            return
        ov.set_visible(True)
        t0, t1 = self.win
        sc, unit = self._tscale(t1 - t0)
        n = len(self.traces)
        if self.mode.get() == "分軌":
            for i, (lb, u, t, y) in enumerate(self.traces):
                k = (t >= t0) & (t <= t1)
                tv, yv = decimate(t[k], y[k]) if k.sum() > 1 else (t, y)
                lo, hi = (float(np.min(yv)), float(np.max(yv))) if len(yv) else (0.0, 1.0)
                span = hi - lo
                if span < max(abs(hi), abs(lo), 1e-3) * 0.02:          # 平的：放在軌中間，不放大雜訊
                    mid = (hi + lo) / 2
                    lo, hi = mid - max(abs(mid) * 0.05, 0.05), mid + max(abs(mid) * 0.05, 0.05)
                base = n - 1 - i
                yn = base + 0.08 + 0.84 * (yv - lo) / (hi - lo)
                col = COLORS[i % len(COLORS)]
                ax.plot(tv * sc, yn, color=col, lw=1.0)
                ax.axhline(base, color=GRID, lw=0.6)
                ax.text(-0.005, base + 0.62, lb, color=col, ha="right", va="center", transform=ax.get_yaxis_transform(),
                        family=self.fam, fontsize=8, fontweight="bold", clip_on=False)
                ax.text(-0.005, base + 0.28, f"{_fmt_v(lo, hi - lo)}～{_fmt_v(hi, hi - lo)} {u}", color="#8C959F", ha="right", va="center",
                        transform=ax.get_yaxis_transform(), family=self.fam, fontsize=7, clip_on=False)
            ax.set_ylim(0, n)
            ax.set_yticks([])
        else:
            lo = hi = None
            for i, (lb, u, t, y) in enumerate(self.traces):
                k = (t >= t0) & (t <= t1)
                tv, yv = decimate(t[k], y[k]) if k.sum() > 1 else (t, y)
                ax.plot(tv * sc, yv, color=COLORS[i % len(COLORS)], lw=1.0, label=f"{lb} ({u})")
                if len(yv):
                    lo = float(np.min(yv)) if lo is None else min(lo, float(np.min(yv)))
                    hi = float(np.max(yv)) if hi is None else max(hi, float(np.max(yv)))
            if lo is not None:
                pad = max((hi - lo) * 0.06, 0.05)
                ax.set_ylim(lo - pad, hi + pad)
            ax.yaxis.set_label_position("left")
            ax.grid(color=GRID, lw=0.6)
            leg = ax.legend(loc="upper left", fontsize=7, ncol=4, facecolor="#111111", edgecolor="#444444",
                            prop={"family": self.fam, "size": 7})
            for tx in leg.get_texts():
                tx.set_color(FG)
        ax.set_xlim(t0 * sc, t1 * sc)
        ax.grid(axis="x", color=GRID, lw=0.6)
        if t0 <= 0 <= t1:
            ax.axvline(0, color="#FF8A3D", lw=0.8, ls="--")
        ax.set_xlabel("")
        ax.text(-0.005, -0.01, unit + "（觸發 = 0）", color="#8C959F", ha="right", va="top", transform=ax.transAxes,
                family=self.fam, fontsize=7)
        # 概覽：整段，第一條（通常 VIN）＋目前視窗框
        f0, f1 = full_window(self._waves())
        for i, (_lb, _u, t, y) in enumerate(self.traces[:4]):
            tv, yv = decimate(t, y, 1500)
            rng = (np.max(yv) - np.min(yv)) or 1.0
            ov.plot(tv, (yv - np.min(yv)) / rng, color=COLORS[i % len(COLORS)], lw=0.6, alpha=0.8)
        ov.axvspan(t0, t1, color="#FFD966", alpha=0.18)
        ov.set_xlim(f0, f1)
        ov.set_ylim(-0.1, 1.1)
        ov.set_xticks([])
        ov.set_yticks([])
        ov.text(-0.005, 0.5, "概覽", color="#8C959F", ha="right", va="center", transform=ov.transAxes,
                family=self.fam, fontsize=8, clip_on=False)
        self.v_info.set(f"{getattr(self, 'title', '')}　{_fmt_t(t0)} → {_fmt_t(t1)}（寬 {_fmt_t(t1 - t0)}）")
        self.cv.draw_idle()

    @staticmethod
    def _tscale(w):
        if w >= 2:
            return 1.0, "s"
        if w >= 2e-3:
            return 1e3, "ms"
        if w >= 2e-6:
            return 1e6, "µs"
        return 1e9, "ns"

    # ---- 滑鼠
    def _x_s(self, e):
        if e.inaxes is self.ov:
            return e.xdata
        if e.inaxes is self.ax and e.xdata is not None:
            sc, _u = self._tscale(self.win[1] - self.win[0])
            return e.xdata / sc
        return None

    def _clamp(self, t0, t1):
        f = full_window(self._waves())
        if f is None:
            return t0, t1
        w = min(t1 - t0, f[1] - f[0])
        t0 = min(max(t0, f[0]), f[1] - w)
        return t0, t0 + w

    def _on_scroll(self, e):
        if self.win is None:
            return
        x = self._x_s(e)
        t0, t1 = self.win
        x = (t0 + t1) / 2 if x is None else x
        k = 0.8 if e.button == "up" else 1.25
        self.win = self._clamp(x - (x - t0) * k, x + (t1 - x) * k)
        self._later()

    def _on_press(self, e):
        if self.win is None:
            return
        if e.dblclick:
            self.observe()
            return
        if e.inaxes is self.ov and e.xdata is not None:                  # 點概覽 → 視窗移到那裡
            w = self.win[1] - self.win[0]
            self.win = self._clamp(e.xdata - w / 2, e.xdata + w / 2)
            self._later()
            return
        if e.inaxes is self.ax and e.button == 1:
            self._drag = (e.x, self.win)

    def _on_motion(self, e):
        if not self._drag or e.x is None:
            return
        x0, (t0, t1) = self._drag
        wpx = max(self.ax.get_window_extent().width, 1)
        dt = -(e.x - x0) / wpx * (t1 - t0)
        self.win = self._clamp(t0 + dt, t1 + dt)
        self._later()

    def _later(self):
        if self._job:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
        self._job = self.after(30, self._run_later)

    def _run_later(self):
        self._job = None
        self.redraw()
