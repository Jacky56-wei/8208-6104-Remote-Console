# -*- coding: utf-8 -*-
"""matplotlib 中文字型：只回傳這台電腦「真的有裝」的字型。

2026-12-02 使用者（Windows 實機）：cmd 視窗一直跳「findfont: Font family 'Noto Sans CJK JP' not found.」→
程式碼寫死了 Linux 才有的 Noto 字型，Windows 沒有就每畫一次圖警告一次。改成：
  · 候選依序 Microsoft JhengHei（Windows）→ Noto Sans CJK TC／JP（Linux）→ DejaVu Sans，只留已安裝的
  · 順便把 matplotlib.font_manager 的 logger 調到 ERROR（找不到字型的警告不再印到 cmd）
"""
from __future__ import annotations

import logging

CANDIDATES = ("Microsoft JhengHei", "Microsoft JhengHei UI", "Noto Sans CJK TC", "Noto Sans CJK JP", "PingFang TC",
              "Heiti TC", "SimHei", "DejaVu Sans")
_CACHE = None


def quiet():
    logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)


def families(prefer=None):
    """已安裝的中文字型清單（至少有 DejaVu Sans，matplotlib 內建）"""
    global _CACHE
    quiet()
    if _CACHE is None:
        try:
            from matplotlib import font_manager as fm
            have = {f.name for f in fm.fontManager.ttflist}
        except Exception:  # noqa: BLE001
            have = set()
        _CACHE = [n for n in CANDIDATES if n in have] or ["DejaVu Sans"]
    out = list(_CACHE)
    if prefer and prefer in out:
        out.remove(prefer)
        out.insert(0, prefer)
    return out


def setup():
    """全域 rcParams：sans-serif 只用已安裝字型、負號正常顯示"""
    import matplotlib
    fam = families()
    matplotlib.rcParams["font.family"] = "sans-serif"
    matplotlib.rcParams["font.sans-serif"] = fam
    matplotlib.rcParams["axes.unicode_minus"] = False
    return fam
