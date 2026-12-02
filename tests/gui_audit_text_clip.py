# -*- coding: utf-8 -*-
"""文字被切掉檢查（2026-12-02 使用者：「全面檢查是否有流程問題？文字顯示不完整」）

做法同 Autotest_tool tests/gui_audit_text_clip.py：走過各種畫面狀態，找「字顯示不完整」的元件
  · Label／Button／Checkbutton／Radiobutton：需要的寬或高（winfo_req*）> 實際分到的
  · 元件被外框切掉（左欄捲動區的 Canvas 不算，那要捲動才看得到）
  · Treeview 表頭字放不下欄寬；Treeview 儲存格內容放不下欄寬（看得到的列）
  · 唯讀下拉／輸入框的值顯示不完整
狀態：開程式（Test ID 3）→ 每個 Test ID／自訂 ARB → CH2／CH4 展開 → ④ 啟用＋認碟 → 擷取完成 → 疊圖 → 實機畫面
→ 雙擊 case 編輯對話框。示範模式，不連儀器、設定不讀不寫。

  DISPLAY=:9 U2_TOOL_DIR=<Autotest_tool> python tests/gui_audit_text_clip.py [--size 1920x1080]
結束碼：0 = 沒有被切掉的字；1 = 有（清單印出來）。Linux 字型（Noto Sans CJK）跟 Windows 微軟正黑體寬度會差一點。
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

TEXT_CLASSES = ("Label", "TLabel", "Button", "TButton", "Checkbutton", "TCheckbutton", "Radiobutton",
                "TRadiobutton", "Labelframe", "TLabelframe")
SLACK = 3


def pump(app, s=0.3):
    t = time.time()
    while time.time() - t < s:
        try:
            app.update_idletasks()
            app.update()
        except tk.TclError:
            return
        time.sleep(0.02)


def walk(w):
    try:
        kids = w.winfo_children()
    except tk.TclError:
        return
    for c in kids:
        yield c
        yield from walk(c)


def text_of(w):
    try:
        return str(w.cget("text") or "").strip()
    except tk.TclError:
        return ""


def _fw(font, text):
    try:
        f = tkfont.nametofont(str(font)) if font else tkfont.nametofont("TkDefaultFont")
    except Exception:  # noqa: BLE001
        try:
            f = tkfont.Font(font=font)
        except Exception:  # noqa: BLE001
            f = tkfont.nametofont("TkDefaultFont")
    return max(f.measure(x) for x in str(text).split("\n"))


def scan(top):
    out = []
    st = ttk.Style()
    for w in walk(top):
        try:
            if not w.winfo_viewable() or w.winfo_toplevel() is not top:
                continue
            cls = w.winfo_class()
        except tk.TclError:
            continue
        if cls in TEXT_CLASSES:
            t = text_of(w)
            if not t or set(t) <= set("▸▾·…-—–| "):
                continue
            rw, rh, aw, ah = w.winfo_reqwidth(), w.winfo_reqheight(), w.winfo_width(), w.winfo_height()
            if aw <= 1 or ah <= 1:
                continue
            why = []
            if cls not in ("Labelframe", "TLabelframe"):
                if rw - aw > SLACK:
                    why.append(f"寬 {aw}/{rw}")
                if rh - ah > SLACK:
                    why.append(f"高 {ah}/{rh}")
            need_w, need_h = min(aw, rw), min(ah, rh)
            gx, gy = w.winfo_rootx(), w.winfo_rooty()
            p = w.master
            while p is not None:
                try:
                    if p.winfo_class() == "Canvas":
                        break
                    px, py, pw, ph = p.winfo_rootx(), p.winfo_rooty(), p.winfo_width(), p.winfo_height()
                except tk.TclError:
                    break
                vw = min(gx + need_w, px + pw) - max(gx, px)
                vh = min(gy + need_h, py + ph) - max(gy, py)
                if pw > 1 and ph > 1 and 0 < vw < need_w - SLACK:
                    why.append(f"被外框切掉寬 {need_w - vw}px")
                    break
                if pw > 1 and ph > 1 and 0 < vh < need_h - SLACK:
                    why.append(f"被外框切掉高 {need_h - vh}px")
                    break
                p = p.master
            if why:
                out.append((cls, t.replace("\n", "⏎")[:50], "、".join(why), str(w)))
        elif cls == "Treeview":
            try:
                cols = list(w.cget("columns"))
                hf = st.lookup("Treeview.Heading", "font") or "TkHeadingFont"
                bf = st.lookup("Treeview", "font") or "TkDefaultFont"
            except tk.TclError:
                continue
            for i, c in enumerate(cols):
                cw = int(w.column(c, "width"))
                h = str(w.heading(c, "text") or "").strip()
                if h and _fw(hf, h) + 10 - cw > SLACK:
                    out.append(("Treeview 表頭", h, f"欄寬 {cw}/{_fw(hf, h) + 10}", f"{w}#{c}"))
                worst = None
                for iid in w.get_children()[:40]:
                    v = w.item(iid, "values")
                    if i < len(v) and str(v[i]):
                        need = _fw(bf, str(v[i])) + 10
                        if need - cw > SLACK and (worst is None or need > worst[1]):
                            worst = (str(v[i]), need)
                if worst:
                    out.append(("Treeview 內容", worst[0][:50], f"欄 {h or c} 寬 {cw}/{worst[1]}", f"{w}#{c}"))
        elif cls in ("TCombobox", "TEntry", "Entry"):
            try:
                state = str(w.cget("state"))
                if "readonly" not in state and "disabled" not in state:
                    continue
                t = str(w.get() or "").strip()
                aw = w.winfo_width()
                f = w.cget("font") if cls == "Entry" else (st.lookup(cls, "font") or "TkTextFont")
            except tk.TclError:
                continue
            if t and aw > 1:
                need = _fw(f, t) + (28 if cls == "TCombobox" else 8)
                if need - aw > SLACK:
                    out.append((cls, t[:50], f"寬 {aw}/{need}", str(w)))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="1920x1080")
    a = ap.parse_args(argv)
    from scope_wave_saver.gui import WaveSaverUI, set_sim_window
    set_sim_window(-8, 10)
    app = WaveSaverUI(demo=True, layout="-", settings="-")
    w_, h_ = (int(x) for x in a.size.split("x"))
    app.geometry(f"{w_}x{h_ - 30}+0+0")
    pump(app, 2.5)
    found = {}

    def take(state, top=None):
        pump(app, 0.6)
        for cls, t, why, wid in scan(top or app):
            found.setdefault((wid, why), (state, cls, t, why))

    take("開程式（Test ID 3）")
    for k in ("SV5", "SV10", "SV11", "SV12", "CUSTOM"):
        app._pick_tpl(k)
        take(f"② {k}")
    app._pick_tpl("SV11")
    app._tog_adv()
    take("② CH2／CH4 展開")
    app._tog_adv()
    for k in ("arb", "trig"):
        app.folds[k].set_open(False)
    app.v["nvme_on"].set(True)
    app._nvme_toggle()
    pump(app, 2.5)
    take("④ 自動認碟＋碟機資訊")
    for k in ("arb", "trig"):
        app.folds[k].set_open(True)
    app.v["folder"].set(tempfile.mkdtemp())
    app.start_arb_capture(loops=1)
    t = time.time()
    pump(app, 1.0)
    while app.cap and app.cap.running and time.time() - t < 120:
        take("擷取中")
        pump(app, 0.5)
    pump(app, 1.5)
    take("擷取完成")
    app.wave.mode.set("疊圖")
    app.wave.redraw()
    take("波形 疊圖")
    app._pick_view("實機")
    take("📷 實機畫面")
    app._pick_view("設計")
    take("📐 PJ2 設計對照")
    w = app._case_edit(0)
    pass
    pump(app, 1.0)
    take("case ARB 編輯對話框", w)
    w.destroy()
    if found:
        print(f"文字顯示不完整：{len(found)} 處（{a.size}）")
        for (wid, _why), (state, cls, t, why) in sorted(found.items(), key=lambda kv: kv[1][0]):
            print(f"  [{state}] {cls}「{t}」{why}　{wid}")
    else:
        print(f"沒有被切掉的字（{a.size}）")
    try:
        app._quit()
    except Exception:  # noqa: BLE001
        pass
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
