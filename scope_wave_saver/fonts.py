# -*- coding: utf-8 -*-
"""matplotlib 中文字型：挑這台電腦真的有的 CJK 字型（2026-12-02 實機：Windows 沒有 Noto Sans CJK，
存下來的上電時序圖中文全變方框，終端機一直刷 findfont: Font family 'Noto Sans CJK JP' not found）。"""
from __future__ import annotations

_CACHE = {}
CANDIDATES = ("Microsoft JhengHei", "Microsoft JhengHei UI", "Noto Sans CJK TC", "Noto Sans CJK JP",
              "Noto Sans TC", "WenQuanYi Zen Hei", "PingFang TC", "Microsoft YaHei", "SimHei")


def cjk():
    """第一個裝了的 CJK 字型名稱（沒有 → None）"""
    if "cjk" not in _CACHE:
        name = None
        try:
            from matplotlib import font_manager as fm
            have = {f.name for f in fm.fontManager.ttflist}
            name = next((n for n in CANDIDATES if n in have), None)
        except Exception:  # noqa: BLE001
            pass
        _CACHE["cjk"] = name
    return _CACHE["cjk"]


def family(*extra):
    """給 matplotlib family= 用：[有裝的 CJK, …extra 裡有裝的, DejaVu Sans]（不放沒裝的字型 → 不會刷 findfont 警告）"""
    out = []
    c = cjk()
    if c:
        out.append(c)
    try:
        from matplotlib import font_manager as fm
        have = {f.name for f in fm.fontManager.ttflist}
    except Exception:  # noqa: BLE001
        have = set()
    for n in extra:
        if n and n in have and n not in out:
            out.append(n)
    out.append("DejaVu Sans")
    return out
