# -*- coding: utf-8 -*-
"""每次擷取的報告圖（2026-12-02 使用者：「波形和實圖要放進 HTML，且 ARB CASE 也要有單一張波形」）。

  · arb_png  ：這個 ARB case 下載到 N6705 的波形（arbtpl.preview，跟 ② 預覽同一條）→ <序號>_ARB波形.png
  · wave_png ：兩台示波器這次擷取的各通道波形（PC 用存下來的資料畫，一通道一列、共用時間軸）→ <序號>_波形.png
  · combined_png：主＋輔全部通道疊在同一張圖（12-04 使用者：「波形就要以 master＋slave 一起」）→ <序號>_波形_合併.png
用 matplotlib Figure（不用 pyplot）→ 可以在擷取的背景執行緒畫。
"""
from __future__ import annotations

import numpy as np

COLORS = ("#F2C744", "#E0457B", "#0E9BD8", "#3BB273", "#8250DF", "#BC4C00", "#0077B3", "#CF222E")
MAX_PTS = 4000


def _fig(w_in, h_in, dpi=90):
    from matplotlib.figure import Figure
    from .mplfont import setup
    setup()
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


COMBO_COLORS = {"VIN": "#E0457B", "VBUS": "#8250DF", "BUSPG": "#3BB273", "IBUS": "#57606A", "CORE": "#0E9BD8",
                "DDRVPP": "#BC4C00", "GPIO": "#9A6700", "DDRIO": "#0077B3", "PHYIO": "#6E40C9", "NFIO": "#1A7F37",
                "NFCORE": "#CF222E", "RSTn": "#F2A100"}


def combined_png(waves, chans, units, slave, master, path, title=""):
    """主＋輔全部通道疊在同一張（同人工報告的 Power On 圖）：同一時間軸（觸發 = 0），電壓左軸、電流（A）右軸；
    畫面超過 2 s → 時間用 s，否則 ms。"""
    rows = [(m, ch, nm) for m in (slave, master) for ch, nm in chans.get(m, []) if (m, ch) in waves]
    if not rows:
        return None
    span = max(float(np.max(waves[(m, ch)][0]) - np.min(waves[(m, ch)][0])) for m, ch, _ in rows)
    k, unit = (1.0, "s") if span > 2.0 else (1e3, "ms")
    fig = _fig(9.0, 4.2)
    ax = fig.add_subplot(111)
    axi = None
    for i, (m, ch, nm) in enumerate(rows):
        t, y = _decimate(*waves[(m, ch)])
        u = (units.get(m) or {}).get(ch, "V")
        col = COMBO_COLORS.get(nm, COLORS[i % len(COLORS)])
        lab = f"{nm}（{'輔' if m == slave else '主'} C{ch}）"
        if u == "A":
            axi = axi or ax.twinx()
            axi.plot(t * k, y, lw=0.6, color=col, alpha=0.35, label=lab + " A")   # 電流雜訊大 → 淡一點，不蓋住電壓
        else:
            ax.plot(t * k, y, lw=1.0, color=col, label=lab)
    ax.axvline(0, color="#9A6700", lw=0.6, ls="--")
    ax.set_xlabel(f"時間 ({unit})　觸發 = 0", fontsize=8)
    ax.set_ylabel("V", fontsize=8)
    ax.grid(alpha=0.25)
    ax.tick_params(labelsize=7)
    hs, ls = ax.get_legend_handles_labels()
    if axi is not None:
        axi.set_ylabel("A", fontsize=8)
        axi.tick_params(labelsize=7)
        h2, l2 = axi.get_legend_handles_labels()
        hs, ls = hs + h2, ls + l2
    ax.legend(hs, ls, fontsize=6.5, ncol=6, loc="upper center", bbox_to_anchor=(0.5, -0.14), frameon=False)
    if title:
        ax.set_title(title, fontsize=9, loc="left")
    fig.subplots_adjust(left=0.07, right=0.94 if axi is not None else 0.98, top=0.92, bottom=0.30)
    fig.savefig(path)
    return path


def tail_means(waves, chans, frac=0.25):
    """各通道波形最後 frac 段的平均（Test Result 表的電壓；畫面最後一段 = 上電後的穩定值）→ {名稱: 值}"""
    out = {}
    for m, lst in chans.items():
        for ch, nm in lst:
            w = waves.get((m, ch))
            if w is None or len(w[1]) < 4:
                continue
            y = np.asarray(w[1], float)
            n = max(1, int(len(y) * frac))
            out[nm] = round(float(np.mean(y[-n:])), 4)
    return out
