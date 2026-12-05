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


def pm_text(v, unit):
    if v is None:
        return "—"
    if unit == "s":
        return f"{v * 1e6:.3g} µs" if abs(v) < 1e-3 else f"{v * 1e3:.4g} ms"
    return f"{v:.4g} {unit}"


def wave_png(waves, chans, units, slave, master, path, title="", pm=None):
    """兩台各通道波形：一通道一列（輔在上、主在下），共用時間軸（ms，觸發 = 0）
    waves {(model, ch): (t, y)}；chans {model: [(ch, name)]}；units {model: {ch: "A"}}
    pm {(model, ch): [「P1 Mean 0.84 V」…]}（12-05「抓波形時以上 P 都要顯示一起抓」→ 標在該通道右上）"""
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
        txt = "　".join((pm or {}).get((m, ch)) or [])
        if txt:
            ax.text(0.997, 0.82, txt, transform=ax.transAxes, fontsize=7, va="top", ha="right", color="#0B5394",
                    bbox={"facecolor": "#FFFFFF", "alpha": 0.85, "edgecolor": "#9EC5E8", "pad": 1.5})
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


def _spread(ys, lo, hi, gap):
    """標籤 y 位置：照原本高低排、彼此至少隔 gap、不超出 lo～hi（12-04 使用者：「label 全在一起看不出來」）"""
    order = sorted(range(len(ys)), key=lambda i: ys[i])
    out = [0.0] * len(ys)
    prev = lo - gap
    for i in order:
        prev = max(ys[i], prev + gap)
        out[i] = prev
    over = prev - hi
    if over > 0:                                         # 頂到上面 → 整串往下推，再由上往下保持間距
        nxt = hi + gap
        for i in reversed(order):
            nxt = min(out[i], nxt - gap)
            out[i] = nxt
    return out


def combined_png(waves, chans, units, slave, master, path, title="", xlim=None, ylim=None):
    """主＋輔全部通道疊在同一張（同人工報告的 Power On 圖）：同一時間軸（觸發 = 0）。
    12-04 使用者：「刻度一樣有錯位」「並非每張圖都一樣位置」「label 要調整好位置」→
    · xlim（s）／ylim（V）由呼叫端給整輪固定值，每張圖刻度、位置都一樣（沒給才依資料）
    · 每條線的名稱標在右邊、上下錯開＋引線，不再擠成一團；電流（A）另放下面小圖
    畫面超過 2 s → 時間用 s，否則 ms。"""
    rows = [(m, ch, nm) for m in (slave, master) for ch, nm in chans.get(m, []) if (m, ch) in waves]
    if not rows:
        return None
    if xlim:
        x0, x1 = float(xlim[0]), float(xlim[1])
    else:
        x0 = min(float(np.min(waves[(m, ch)][0])) for m, ch, _ in rows)
        x1 = max(float(np.max(waves[(m, ch)][0])) for m, ch, _ in rows)
    k, unit = (1.0, "s") if (x1 - x0) > 2.0 else (1e3, "ms")
    has_a = any((units.get(m) or {}).get(ch, "V") == "A" for m, ch, _ in rows)
    fig = _fig(9.0, 4.6)
    if has_a:
        gs = fig.add_gridspec(2, 1, height_ratios=[4, 1], hspace=0.08)
        ax, axi = fig.add_subplot(gs[0]), None
        axi = fig.add_subplot(gs[1], sharex=ax)
    else:
        ax, axi = fig.add_subplot(111), None
    labs = []
    for i, (m, ch, nm) in enumerate(rows):
        t, y = waves[(m, ch)]
        t, y = np.asarray(t, float), np.asarray(y, float)
        sel = (t >= x0) & (t <= x1)
        if not np.any(sel):
            continue
        t, y = _decimate(t[sel], y[sel])
        u = (units.get(m) or {}).get(ch, "V")
        col = COMBO_COLORS.get(nm, COLORS[i % len(COLORS)])
        if u == "A" and axi is not None:
            axi.plot(t * k, y, lw=0.6, color=col, alpha=0.6)
            axi.text(0.995, 0.92, f"{nm} (A)", transform=axi.transAxes, ha="right", va="top", fontsize=7, color=col)
        else:
            ax.plot(t * k, y, lw=1.0, color=col)
            n = max(1, len(y) // 20)
            labs.append((f"{nm}（{'輔' if m == slave else '主'}）", col, float(t[-1] * k), float(np.median(y[-n:]))))
    ax.set_xlim(x0 * k, x1 * k)
    if ylim:
        ax.set_ylim(float(ylim[0]), float(ylim[1]))
    for a in (ax, axi):
        if a is None:
            continue
        a.axvline(0, color="#9A6700", lw=0.6, ls="--")
        a.grid(alpha=0.25)
        a.tick_params(labelsize=7)
    ax.set_ylabel("V", fontsize=8)
    if axi is not None:
        axi.set_ylabel("A", fontsize=8)
        axi.set_xlabel(f"時間 ({unit})　觸發 = 0", fontsize=8)
        for lb in ax.get_xticklabels():
            lb.set_visible(False)
    else:
        ax.set_xlabel(f"時間 ({unit})　觸發 = 0", fontsize=8)
    if labs:
        lo, hi = ax.get_ylim()
        ys = _spread([min(max(y, lo), hi) for *_a, y in labs], lo, hi, (hi - lo) * 0.075)
        for (txt, col, xe, ye), yl in zip(labs, ys):
            ax.annotate(txt, xy=(xe, min(max(ye, lo), hi)), xycoords="data",
                        xytext=(1.012, (yl - lo) / (hi - lo)), textcoords="axes fraction",
                        fontsize=6.8, color=col, va="center", ha="left", annotation_clip=False,
                        arrowprops=dict(arrowstyle="-", color=col, lw=0.5, alpha=0.7, shrinkA=0, shrinkB=0))
    if title:
        ax.set_title(title, fontsize=9, loc="left")
    fig.subplots_adjust(left=0.07, right=0.84, top=0.92, bottom=0.11)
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
