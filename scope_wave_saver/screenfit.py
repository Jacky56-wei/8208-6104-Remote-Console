# -*- coding: utf-8 -*-
"""螢幕（LCD）大小自動偵測（2026-11-30 使用者：「LCD 大小改為自動偵測」）

以前視窗寫死 1920×1040、字型固定點數：螢幕不是 1920×1080，或 Windows 顯示比例不是 100 % 時版面會跑掉。
現在照 All in Test tool 的做法（共用元件 `u2core/uiscale`）：
  1. 建視窗前宣告 Windows DPI aware → Tk 拿到的是螢幕實際像素（不會被 125 %／150 % 顯示比例騙成 1536×864）
  2. 縮放 = 實際像素 ÷ 1920×1080（取寬高較小者），夾在 80 %～150 %；1920×1080 一律 100 %
     例：2560×1440 → 133 %；3840×2160 → 150 %；1366×768 → 80 %（其餘捲動）
  3. 視窗大小跟著實際螢幕（留工作列），Windows 開最大化
  4. 工具列「UI 縮放 ▾」可手動改（自動／80…150 %），存 `%APPDATA%\\scope_wave_saver\\ui_scale.json`，重開後生效
讀不到 u2core.uiscale（Autotest_tool 太舊）時用本檔的備援做法，結果相同。
"""
from __future__ import annotations

import json
import os
import sys

BASE_W, BASE_H = 1920, 1080
MIN_F, MAX_F = 0.80, 1.50
CHOICES = ("auto", "80", "90", "100", "110", "125", "150")
PT_PER_PX_100 = 96 / 72
TASKBAR_PX = 40                     # 1080p 留給工作列的高度（跟著縮放）


def _us():
    try:
        from u2core import uiscale
        return uiscale
    except Exception:  # noqa: BLE001
        return None


def scale_path():
    from .foldui import layout_path
    p = layout_path("")
    d = os.path.dirname(p) if p and p != "-" else os.path.expanduser("~")
    return os.path.join(d, "ui_scale.json")


def load():
    try:
        with open(scale_path(), encoding="utf-8") as f:
            v = str(json.load(f).get("scale", "auto"))
        return v if v in CHOICES else "auto"
    except Exception:  # noqa: BLE001
        return "auto"


def save(v):
    v = str(v)
    if v not in CHOICES:
        raise ValueError(v)
    p = scale_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump({"scale": v}, f)


def auto_factor(w, h):
    us = _us()
    if us and hasattr(us, "auto_factor"):
        return us.auto_factor(w, h)
    try:
        f = min(float(w) / BASE_W, float(h) / BASE_H)
    except (TypeError, ValueError, ZeroDivisionError):
        return 1.0
    return round(max(MIN_F, min(MAX_F, f)), 3)


def factor(w, h, setting=None):
    s = setting if setting is not None else load()
    return auto_factor(w, h) if s == "auto" else int(s) / 100.0


def dpi_aware():
    """建 tk.Tk 之前呼叫：Windows 宣告 per-monitor DPI aware（其他平台不做事）→ 是否有設"""
    us = _us()
    if us and hasattr(us, "dpi_aware"):
        return us.dpi_aware()
    if not sys.platform.startswith("win"):
        return False
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:  # noqa: BLE001
            ctypes.windll.user32.SetProcessDPIAware()
        return True
    except Exception:  # noqa: BLE001
        return False


def apply(root, setting=None):
    """建 UI 之前呼叫：依偵測到的螢幕大小設 Tk scaling → (倍數, 設定, (寬, 高))"""
    s = setting if setting is not None else load()
    try:
        w, h = int(root.winfo_screenwidth()), int(root.winfo_screenheight())
    except Exception:  # noqa: BLE001
        w, h = BASE_W, BASE_H
    f = factor(w, h, s)
    try:
        root.tk.call("tk", "scaling", PT_PER_PX_100 * f)
    except Exception:  # noqa: BLE001
        f = 1.0
    root._ui_scale = (f, s, (w, h))                       # u2core.uiscale 的選單也讀這個
    return f, s, (w, h)


def geometry(sw, sh, f=1.0):
    """偵測到的螢幕 → (視窗寬, 高, 最小寬, 最小高)：寬度用滿、高度留工作列；最小尺寸不超過螢幕"""
    sw, sh = max(int(sw or BASE_W), 640), max(int(sh or BASE_H), 480)
    w = sw
    h = max(sh - int(round(TASKBAR_PX * max(f, 1.0))), 480)
    return w, h, min(1280, w), min(720, h)


def label(v):
    return "自動（依解析度）" if v == "auto" else f"{v} %"


def describe(root):
    f, s, wh = getattr(root, "_ui_scale", (1.0, "auto", (BASE_W, BASE_H)))
    return f"偵測到螢幕 {wh[0]}×{wh[1]} → UI {round(f * 100)} %（{label(s)}）"


def menubutton(parent, root, text="UI 縮放 ▾"):
    """工具列「UI 縮放 ▾」（同 All in Test tool 的共用選單；存本工具自己的 ui_scale.json）"""
    us = _us()
    if us and hasattr(us, "menubutton"):
        return us.menubutton(parent, root, load, save, text=text)
    import tkinter as tk
    from tkinter import messagebox, ttk
    mb = ttk.Menubutton(parent, text=text)
    m = tk.Menu(mb, tearoff=False)
    var = tk.StringVar(root, value=load())

    def _set():
        try:
            save(var.get())
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("UI 縮放", f"存檔失敗：{e}", parent=root)
            return
        messagebox.showinfo("UI 縮放", f"已設為 {label(var.get())}，重新開啟程式後生效。\n目前：{describe(root)}",
                            parent=root)
    for v in CHOICES:
        m.add_radiobutton(label=label(v), value=v, variable=var, command=_set)
    mb["menu"] = m
    return mb
