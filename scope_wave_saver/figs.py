# -*- coding: utf-8 -*-
"""每次擷取的報告圖（2026-12-02 使用者：「波形和實圖要放進 HTML，且 ARB CASE 也要有單一張波形」）。

  · arb_png  ：這個 ARB case 下載到 N6705 的波形（arbtpl.preview，跟 ② 預覽同一條）→ <序號>_ARB波形.png
  · wave_png ：兩台示波器這次擷取的各通道波形（PC 用存下來的資料畫，一通道一列、共用時間軸）→ <序號>_波形.png
用 matplotlib Figure（不用 pyplot）→ 可以在擷取的背景執行緒畫。
"""
from __future__ import annotations

import numpy as np

COLORS = ("#F2C744", "#E0457B", "#0E9BD8", "#3BB273", "#8250DF", "#BC4C00", "#0077B3", "#CF222E")
FONTS = ["Microsoft JhengHei", "Noto Sans CJK TC", "Noto Sans CJK JP", "DejaVu Sans"]
MAX_PTS = 4000


def _fig(w_in, h_in, dpi=90):
    from matplotlib.figure import Figure
    import matplotlib
    matplotlib.rcParams["font.sans-serif"] = FONTS + list(matplotlib.rcParams.get("font.sans-serif", []))
    matplotlib.rcParams["axes.unicode_minus"] = False
    return Figure(figsize=(w_in, h_in), dpi=dpi, facecolor="#FFFFFF")


def _decimate(t, y, n=MAX_PTS):
    """min/max 抽點（保留突波），最多 n 點"""
    t = np.asarray(t, float)
    y = np.asarray(y, float)
    if len(t) <= n:
        return t, y
    k = int(np.ceil(len(t) / (n // 2)))
    m = (len(t) // k) * k
    tt = t[:m].reshape(-1, k)
    yy = y[:m].reshape(-1, k)
    i_mn, i_mx = yy.argmin(1), yy.argmax(1)
    r = np.arange(len(yy))
    first = np.minimum(i_mn, i_mx)
    second = np.maximum(i_mn, i_mx)
    t2 = np.column_stack([tt[r, first], tt[r, second]]).ravel()
    y2 = np.column_stack([yy[r, first], yy[r, second]]).ravel()
    return t2, y2


def arb_png(cfg, path, title=""):
    """ARB case 波形（N6705 下載的那一條；t = 0 → *TRG）"""
    from . import arbtpl as T
    tt, vv = T.preview(cfg)
    fig = _fig(9.0, 2.2)
    ax = fig.add_subplot(111)
    ax.plot([x * 1e3 for x in tt], vv, color="#0E9BD8", lw=1.6, drawstyle="default")
    ax.set_xlabel("時間 (ms)　t = 0 → *TRG", fontsize=8)
    ax.set_ylabel("V", fontsize=8)
    ax.set_title(title, fontsize=9, loc="left")
    ax.grid(alpha=0.3)
    ax.tick_params(labelsize=7)
    fig.subplots_adjust(left=0.07, right=0.99, top=0.86, bottom=0.22)
    fig.savefig(path)
    return path


def wave_png(waves, chans, units, slave, master, path, title=""):
    """兩台各通道波形：一通道一列（輔在上、主在下），共用時間軸（ms，觸發 = 0）
    waves {(model, ch): (t, y)}；chans {model: [(ch, name)]}；units {model: {ch: "A"}}"""
    rows = [(m, ch, nm) for m in (slave, master) for ch, nm in chans.get(m, []) if (m, ch) in waves]
    if not rows:
        return None
    fig = _fig(9.0, 0.62 * len(rows) + 0.7)
    axs = fig.subplots(len(rows), 1, sharex=True)
    axs = np.atleast_1d(axs)
    for i, (ax, (m, ch, nm)) in enumerate(zip(axs, rows)):
        t, y = _decimate(*waves[(m, ch)])
        u = (units.get(m) or {}).get(ch, "V")
        ax.plot(t * 1e3, y, lw=0.9, color=COLORS[(ch - 1) % len(COLORS)])
        ax.axvline(0, color="#9A6700", lw=0.6, ls="--")
        role = "輔" if m == slave else "主"
        ax.text(0.003, 0.82, f"{role} {m} C{ch} {nm} ({u})", transform=ax.transAxes, fontsize=7, va="top",
                bbox={"facecolor": "#FFFFFF", "alpha": 0.8, "edgecolor": "none", "pad": 1})
        ax.grid(alpha=0.25)
        ax.tick_params(labelsize=6)
        if i == 0 or m != rows[i - 1][0]:
            ax.set_facecolor("#F7FBFD" if m == slave else "#FFFFFF")
    axs[-1].set_xlabel("時間 (ms)　觸發 = 0", fontsize=8)
    if title:
        fig.suptitle(title, fontsize=9, x=0.01, ha="left")
    fig.subplots_adjust(left=0.06, right=0.99, top=1 - 0.35 / (0.62 * len(rows) + 0.7), bottom=0.5 / (0.62 * len(rows) + 0.7),
                        hspace=0.08)
    fig.savefig(path)
    return path
