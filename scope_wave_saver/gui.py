# -*- coding: utf-8 -*-
"""雙示波器 ＋ N6705 ARB 波形工具（簡化版，2026-12-02）

2026-12-02 使用者：「把雙示波器+6705 再簡化」「控制 ARB 加兩台示波器波形抓取」「多一個自動認碟功能，因為 NVMe rescan」
「做一個 6705 ARB 設定頁面 不局限 test id」→ 只留：
  ① 儀器連線（8208HD 主／6104B 輔／N6705；背景自動連線、對時、主輔同步、Auto scale）
  ② N6705 ARB 設定：Test ID 3／5／10／11／12，或「自訂 ARB」（u2core.arbmodule.ArbPanel，N6705 前面板全部形狀）
  ③ 觸發＋擷取：主觸發通道／準位／斜率、時基、次數、存檔位置
  ④ 自動認碟：測試主機 agent（Windows w2agent／Linux u2agent，u2core.pclink 開程式自動連線）NVMe rescan；
     測試主機 OS 切換（Linux／Win11 雙系統，u2core.osswitch：下次開機、設為預設、切換並重開）
     （手動 ↻、上電／ARB 後自動 rescan 判定）
  右欄：兩台實機畫面（SCREEN_DUMP 上下接合）、Rail 時序整理、NVMe 認碟表（擷取結果卡 12-02 拿掉）
拿掉：DUT 規格／設計表判比、通道＋bus name 表、P1–P24 設定表（12-05 起改固定 P：CH1–CH11 Mean、CH9／CH10 Rise、Δt VIN→VBUS）、上電時序、突波雜訊、合一張、讀回／寫入儀器設定。

    U2_TOOL_DIR=<Autotest_tool 路徑> python -m scope_wave_saver.gui            ← 接實機（預設）
    U2_TOOL_DIR=<Autotest_tool 路徑> python -m scope_wave_saver.gui --demo     ← 示範（模擬示波器＋模擬 N6705）
"""
from __future__ import annotations

import datetime as _dt
import time
import json
import os
import queue
import re
import sys
import threading
import tkinter as tk
from tkinter import ttk

from .tooldir import setup as _tool_setup  # noqa: E402
_TOOL = _tool_setup() or os.environ.get("U2_TOOL_DIR") or ""   # 自動找 Autotest_tool（見 tooldir.py）

from . import tkfit as TF  # noqa: E402
from .rails import MASTER_DEF, NAMES, NCH, SLAVE_DEF, TRIG_NAME, UNIT_A, VNOM  # noqa: E402

PASS_C, FAIL_C, ERR_C = ("#1a7f37", "#dafbe1"), ("#cf222e", "#ffebe9"), ("#9a6700", "#fff8c5")
TITLE_M = {"8208HD": "WaveRunner 8208HD（8 CH）", "6104B": "HDO6104B（4 CH）"}
ADDR = {"8208HD": "USB0::0x05FF::0x1023::5003N60268::0::INSTR", "6104B": "USB0::0x05FF::0x1023::5108N13350::0::INSTR"}
APP_TITLE = "雙示波器 ＋ N6705 ARB 波形工具 v2.0（8208HD 主 ＋ 6104B 輔 ＋ N6705）"


def _cfg_dir():
    if os.name == "nt":
        return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "scope_wave_saver")
    return os.path.join(os.path.expanduser("~"), ".config", "scope_wave_saver")


def settings_path():
    return os.environ.get("SCOPE_SETTINGS", "").strip() or os.path.join(_cfg_dir(), "settings.json")


# 自動儲存的欄位（密碼不存）
GATE_FAIL = ("記 FAIL、繼續下一個", "停止（留現場）")     # 認碟關卡逾時（12-04 使用者：ramp 超出一定值就會認不到 NVMe）
SAVE_KEYS = ("addr_8208HD", "addr_6104B", "addr_N6705", "trig_src", "trig_level", "trig_slope", "trig_mode", "tdiv", "delay", "tdiv_s", "delay_s",
             "cap_n", "cap_to", "folder", "prefix", "fmt_trc", "fmt_csv", "fmt_npz", "arb_ch", "arb_lb", "arb_tpl",
             "arb_loops", "arb_end", "arb_force", "nvme_on", "nvme_wait", "nvme_gate", "nvme_gate_s", "nvme_gate_fail", "nvme_reboot", "nvme_reboot_each",
             "nvme_auto", "nvme_settle", "nvme_timeout", "nvme_retries", "nvme_expect", "nvme_stop_drop", "nvme_remove",
             "shot_every", "live", "ref", "ps_volt", "ps_curr")


class _HostS:
    """給 u2core.osswitch.row 用的 S：其他都交給 All in Test 共用的 shared S，只有
    test_running（擷取中不能切 OS）與 sim（示範模式）換成這支工具的。pclink 本身的 any_running 不動（擷取中照樣自動重連）"""

    def __init__(self, S, busy, sim):
        self._S, self._busy, self.sim = S, busy, sim

    def test_running(self):
        try:
            return bool(self._busy())
        except Exception:  # noqa: BLE001
            return True

    def __getattr__(self, k):
        return getattr(self._S, k)


class WaveSaverUI(tk.Tk):
    TRIG_RUN_STATES = ("waiting", "arb")          # 觸發燈條流水的時機：已 arm 等觸發、N6705 ARB 跑中
    STATE_SHORT = {"nvme": "認碟中", "arb": "ARB 跑中", "arming": "arm", "waiting": "等觸發", "reading": "存檔中",
                   "paused": "暫停"}                    # case 表「進度」欄用的短字
    STATE_TXT = {"nvme": "等測試主機 rescan 認盤", "arb": "N6705 ARB 啟動", "arming": "arm 中（輔 → 主）",
                 "waiting": "已 arm，等觸發", "reading": "讀取 / 存檔中", "paused": "⏸ 暫停"}

    def __init__(self, demo=True, layout="", settings=None):
        super().__init__()
        self.title(APP_TITLE + ("　— 示範（模擬示波器）" if demo else ""))
        self.demo = demo
        self._place_window()
        self._style()
        self.v = {}
        self.q_ui = queue.Queue()                 # 背景執行緒 → UI（Tk 只在主執行緒更新）
        self.cap = None
        self.last_trig = {}                       # 上次「套用觸發」的內容（重連後重新套用）
        self.snap = {}
        self.master_model = tk.StringVar(self, value=MASTER_DEF)
        self.bus = None
        self.links = {}
        self.psu = None                           # N6705 Link（ARB）
        self.pclink = None                        # 測試主機（w2agent／u2agent）：All in Test 共用連線 u2core.pclink
        self._settings_file = settings_path() if settings is None else settings
        from .foldui import LayoutStore
        self.ui_store = LayoutStore(layout)
        self.folds = {}
        self.nvme_tab = None
        self._build()
        self._load_settings()
        self._make_links()
        self.after(100, self._pump)
        self.protocol("WM_DELETE_WINDOW", self._quit)

    # ------------------------------------------------------------------ 樣式 / 視窗
    def _style(self):
        from .mplfont import setup as _mpl_font
        _mpl_font()                                   # matplotlib 只用已安裝的中文字型（不再刷 findfont 警告）
        try:
            from u2core.theme import FAM, apply as _theme
            st = _theme(self)
        except Exception:  # noqa: BLE001
            FAM, st = "Noto Sans CJK TC", ttk.Style(self)
        import tkinter.font as tkfont
        for n in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
            try:
                tkfont.nametofont(n).configure(family=FAM, size=10)
            except tk.TclError:
                pass
        self.fam = FAM
        try:
            from u2core.theme import BLUE as _HEAD
        except Exception:  # noqa: BLE001
            _HEAD = "#00A0E0"
        self.head_c = _HEAD
        st.configure("Trig.TLabel", font=(FAM, 11, "bold"), foreground=_HEAD)

    def _place_window(self):
        """LCD 大小自動偵測（screenfit）：依螢幕設 UI 縮放與視窗大小；Windows 開最大化。"""
        from . import screenfit as SF
        f, _s, (sw, sh) = SF.apply(self)
        self.update_idletasks()
        w, h, mw, mh = SF.geometry(sw, sh, f)
        self.geometry(f"{w}x{h}+0+0")
        self.minsize(mw, mh)
        try:
            if sys.platform == "win32":
                self.state("zoomed")
        except tk.TclError:
            pass

    def _sv(self, k, d):
        if k not in self.v:
            self.v[k] = tk.StringVar(self, value=str(d))
        return self.v[k]

    def _bv(self, k, d):
        if k not in self.v:
            self.v[k] = tk.BooleanVar(self, value=bool(d))
        return self.v[k]

    # ------------------------------------------------------------------ 設定自動儲存
    def _load_settings(self):
        p = self._settings_file
        if not p or p == "-":
            return
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        self._hv_saved = {k: d[k] for k in ("scope_vdiv", "scope_names", "scope_roles", "scope_hv_time") if k in d}
        for k in SAVE_KEYS:
            if k in d and k in self.v:
                try:
                    self.v[k].set(d[k])
                except (tk.TclError, ValueError):
                    pass
        for k, val in (d.get("arb_params") or {}).items():
            if k in self.v:
                try:
                    self.v[k].set(val)
                except (tk.TclError, ValueError):
                    pass
        mt = re.match(r"\s*C(\d+)\s*(\S*)", str(d.get("trig_src", "")))
        if mt and 1 <= int(mt.group(1)) <= NCH[MASTER_DEF]:          # 12-04 接線改過：名字跟現在接線走
            c = int(mt.group(1))
            now = NAMES[MASTER_DEF][c - 1]
            self.v["trig_src"].set(f"C{c}  {now}")
            if mt.group(2) and mt.group(2) != now:                   # 這個通道換了訊號 → 準位改成新訊號的 50 %
                vn = self._trig_vnom(now)
                if vn:
                    self.v["trig_level"].set(f"{vn * 0.5:g}")
        if str(d.get("arb_lb", "")).strip().upper() in ("VIN 12V", "VIN"):   # 12-02 起 CH3 標籤不帶電壓
            self.v["arb_lb"].set(f"CH{self._arb_sel_ch()}")
        self.v["ps_volt"].set("0")                    # 電源手動每次開程式都從 0 V 開始（不沿用上次）
        if isinstance(d.get("arb_custom"), dict):
            self._custom_set(d["arb_custom"])
        if isinstance(d.get("case_ovr"), dict):
            self._case_ovr = {k: dict(v) for k, v in d["case_ovr"].items() if isinstance(v, dict) and v}
            self._case_n.update({k: d.get("case_n", {}).get(k) for k in self._case_ovr})
        try:
            self._style_ch_btns()
            self._pick_tpl(self.v["arb_tpl"].get() or "SV3", keep_slope=True)
            self._sync_trig_level()
            self._nvme_toggle(start=False)
        except Exception:  # noqa: BLE001
            pass

    def autosave(self):
        p = self._settings_file
        if not p or p == "-":
            return
        d = {}
        for k in SAVE_KEYS:
            if k in self.v:
                try:
                    d[k] = self.v[k].get()
                except tk.TclError:
                    pass
        try:
            d["arb_custom"] = self._custom_get().to_dict()
        except Exception:  # noqa: BLE001
            pass
        # 12-04：Test ID 參數（VIN 標稱、t1、margin %…）也存，重開程式不再變回預設（之前 VIN 每次回到 12）
        d["arb_params"] = {k: var.get() for k, var in self.v.items()
                           if k.startswith("arb_") and k.count("_") >= 2 and k.split("_")[1] in self._T.FIELDS}
        # 12-04 使用者：「示波器 SCALE H/V 請吃 ScopeWaveSaver 最後設定」→ All in Test tool（u2core.swshv）讀這份：
        #   最後讀回／Auto scale 後的每通道 V/div、Offset（主、輔）＋通道名稱；H（T/div、Delay）在上面的 tdiv／delay／tdiv_s／delay_s
        vh = getattr(self, "scope_vhold", {}) or {}
        if vh:
            d["scope_vdiv"] = {m: [{k: r.get(k) for k in ("ch", "vdiv", "offset")} for r in rows]
                               for m, rows in vh.items()}
            d["scope_names"] = {m: list(NAMES.get(m, [])) for m in vh}
            d["scope_roles"] = {"master": self.master_model.get(), "slave": SLAVE_DEF}
            d["scope_hv_time"] = getattr(self, "_vhold_time", "") or time.strftime("%Y-%m-%d %H:%M:%S")
        else:                                            # 這次開程式還沒讀回 → 保留上次存的（不要被蓋掉）
            d.update(getattr(self, "_hv_saved", {}) or {})
        d["case_ovr"] = {k: v for k, v in getattr(self, "_case_ovr", {}).items() if v}
        d["case_n"] = {k: self._case_n.get(k) for k in d["case_ovr"]}
        try:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=1)
        except OSError:
            pass

    # ------------------------------------------------------------------ 版面
    def _build(self):
        try:
            from u2core.ui import Tip, UnifiedBody
        except Exception as e:  # noqa: BLE001
            raise SystemExit(f"需要 All in Test tool 的 u2core（設 U2_TOOL_DIR）：{e}")
        self.Tip = Tip
        # ---- 工具列：每頁一個主要按鈕（⚡ ARB＋擷取），停止白底紅字
        bar = ttk.Frame(self, padding=(10, 8, 10, 4))
        bar.pack(fill="x")
        self.btn_arb = ttk.Button(bar, text="⚡ ARB＋擷取", style="Start.TButton", width=14, command=self.start_arb_capture)
        self.btn_arb.pack(side="left")
        self.btn_stop = ttk.Button(bar, text="■ 停止", style="Stop.TButton", state="disabled", width=10, command=self.stop_capture)
        self.btn_stop.pack(side="left", padx=6)
        self.btn_go = ttk.Button(bar, text="▶ 只擷取（不跑 ARB）", width=18, command=self.start_capture)
        self.btn_go.pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="⛔ N6705 安全中止", style="Stop.TButton", width=16, command=self.psu_abort).pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="📷 存上下實圖", width=13, command=lambda: self.do_save()).pack(side="left", padx=(0, 6))
        # 12-04 使用者：「做一個讀回儀器設定，因為會人工設好」→ 頂列也放一顆；開始擷取前也會自動讀回一次
        b_rd = ttk.Button(bar, text="⇩ 讀回儀器設定", width=14, command=lambda: self.read_hv())
        b_rd.pack(side="left", padx=(0, 6))
        self.Tip(b_rd, "兩台示波器目前的設定讀回 UI：主／輔 T/div、Delay，主觸發通道／準位／斜率，各通道 V/div／Offset"
                       "（擷取後照這組還原，不做 Auto scale）。按 ▶ 開始時也會先自動讀回一次，人工在示波器上調好的不會被蓋掉。")
        self.btn_html = ttk.Button(bar, text="📄 匯出 HTML", width=13, state="disabled", command=self.export_html)
        self.btn_html.pack(side="left", padx=(0, 6))
        self._last_run = ""
        self.lb_v = tk.Label(bar, text="已同步" if self.demo else "未連線", font=(self.fam, 15, "bold"),
                             fg=(PASS_C if self.demo else ERR_C)[0], bg=(PASS_C if self.demo else ERR_C)[1], width=8)
        self.lb_v.pack(side="right")
        ttk.Label(bar, text="主 / 輔觸發", style="U.Muted.TLabel").pack(side="right", padx=4)
        from . import screenfit as SF
        self.btn_scale = SF.menubutton(bar, self)
        self.btn_scale.pack(side="right", padx=(0, 12))
        Tip(self.btn_scale, lambda: SF.describe(self) + "\n選「自動」= 依螢幕實際像素縮放（1920×1080 = 100 %）；改了重新開啟後生效")
        Tip(self.btn_arb, "輔 arm → 主 arm → N6705 下載 ② 的 ARB → OUTP ON → *TRG → 等主觸發 → 讀 / 存；"
                          "Test ID 逐 case 一次 ARB、自訂 ARB 每次擷取跑一次。沒觸發 → 強制擷取存波形＋Auto scale（② 可關）")
        Tip(self.btn_go, "不動 N6705，兩台 arm 後等 DUT 上／下電觸發；次數在 ③")
        Tip(self.btn_html, "每次擷取結束會自動在 run 資料夾產生「報告.html」（單一檔、圖內嵌）；"
                           "這顆重產最近一次的報告並用瀏覽器打開")
        bar2 = ttk.Frame(self, padding=(10, 0, 10, 2))
        bar2.pack(fill="x")
        self.v_status = tk.StringVar(self, value="連線中…")
        ttk.Label(bar2, textvariable=self.v_status, anchor="e", foreground="#0969da").pack(side="right")
        if self.demo:
            ttk.Label(bar2, text="【示範模式 · 模擬示波器】", foreground="#9a6700").pack(side="left")
        # 狀態列兩條流水燈（u2core.breathbar）：觸發中／N6705 輸出中
        self._trig_state, self._psu_state = "idle", "—"
        self.v_trig_bar, self.v_psu_bar = tk.StringVar(self, value="觸發：待命"), tk.StringVar(self, value="N6705：未連線")
        lit = ttk.Frame(bar2)
        lit.pack(side="left", fill="x", expand=True, padx=(12, 12))
        lit.columnconfigure(1, weight=1)
        lit.columnconfigure(3, weight=1)
        self.trig_bar = self.psu_bar = None
        try:
            from u2core.breathbar import BreathBar
            for col, var, attr, fn in ((0, self.v_trig_bar, "trig_bar", lambda: self._trig_state),
                                       (2, self.v_psu_bar, "psu_bar", lambda: self._psu_state)):
                ttk.Label(lit, textvariable=var, width=18, style="U.Muted.TLabel").grid(
                    row=0, column=col, sticky="w", padx=(0 if col == 0 else 16, 6))
                bb = BreathBar(lit, state=fn)
                bb.grid(row=0, column=col + 1, sticky="we")
                setattr(self, attr, bb)
        except Exception as e:  # noqa: BLE001
            print(f"⚠ 燈條載入失敗（u2core.breathbar）：{e}")
        self.after(1500, self._psu_out_tick)

        # 版型例外：左設定 / 右兩台實圖並排（不用 v9 切換列）
        from u2core import pagetpl
        if not getattr(pagetpl, "_ws_patched", False):
            _orig = pagetpl.install
            pagetpl.install = lambda b, _o=_orig: None if getattr(b, "_no_tpl", False) else _o(b)
            pagetpl._ws_patched = True
        body = UnifiedBody(self, left_ratio=1125 / 1920, monitor=True, monitor_title="雙示波器 執行監看")
        body._no_tpl = True
        body.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.body = body
        self._conn(body)
        self._fold_conn(body)
        page = body.page
        page.columnconfigure(0, weight=1)
        page.rowconfigure(0, weight=1)
        from .foldui import FoldStack
        stack = FoldStack(page, store=self.ui_store, group="left")
        stack.grid(row=0, column=0, sticky="nsew")
        self.left_stack = stack
        self._arb_card(self._left_card("arb", "N6705 ARB 設定（Test ID 或自訂）", 2))
        self._trigger(self._left_card("trig", "觸發＋擷取（主觸發、時基、次數、存檔）", 3))
        self._nvme_card(self._left_card("nvme_cfg", "測試主機：Linux／Win11 切換＋自動認碟（NVMe rescan）", 4))
        self._monitor(body)
        self.after(200, self._restore_sashes)
        self.after(400, lambda: self.body.pw.bind("<ButtonRelease-1>", lambda _e: self._persist_sash(), add="+"))

    def _left_card(self, key, title, num, default_open=True):
        from .foldui import FoldCard, numbered
        c = FoldCard(self.left_stack, key, numbered(num, title), store=self.ui_store,
                     default_open=default_open, tip=getattr(self, "Tip", None))
        self.left_stack.add(c)
        self.folds[key] = c
        return c.body

    def _fold_conn(self, body):
        from .foldui import adapt_section
        box = getattr(body.conn, "master", None)
        if box is None:
            return
        st = adapt_section(box, "conn", "① 儀器連線", store=self.ui_store, tip=getattr(self, "Tip", None))
        if st:
            self.folds["conn"] = st

    def _restore_sashes(self):
        sp = self.ui_store.sash("left_right")
        if not sp or not hasattr(self, "body"):
            return
        self.body._sash_done = True
        try:
            self.body.pw.sashpos(0, int(sp))
        except tk.TclError:
            pass

    def _persist_sash(self):
        try:
            self.ui_store.set_sash("left_right", self.body.pw.sashpos(0))
        except tk.TclError:
            pass

    def _apply_fold(self, fold="", unfold=""):
        """測試 / 截圖：強制收合或展開（key：conn,arb,trig,nvme_cfg,shots,railt,saved,nvme）"""
        for s, on in ((fold, False), (unfold, True)):
            for k in [x.strip() for x in (s or "").split(",") if x.strip()]:
                f = self.folds.get(k)
                if f is None:
                    continue
                if hasattr(f, "set_open"):
                    f.set_open(on)
                elif isinstance(f, dict) and "set_open" in f:
                    f["set_open"](on)

    # ------------------------------------------------------------------ ① 儀器連線
    def _conn(self, body):
        """① 單列狀態條：色點＋型號；位址收進 ⚙。測試主機（w2agent／u2agent）開程式就自動連線。"""
        from u2core.ui import Dot
        from .n6705 import DEF_ADDR
        self.rows, self.st_var, self.idn_var, self.bg_warn = {}, {}, {}, {}
        for m in (MASTER_DEF, SLAVE_DEF):
            self._sv(f"addr_{m}", ADDR[m])
        self._sv("addr_N6705", DEF_ADDR)
        strip = ttk.Frame(body.conn)
        strip.pack(fill="x", pady=(0, 2))
        items = ((MASTER_DEF, "8208HD", "主"), (SLAVE_DEF, "6104B", "輔"), ("N6705", "N6705", "ARB"))
        for m, short, role in items:
            chip = ttk.Frame(strip)
            chip.pack(side="left", padx=(0, 14))
            self.st_var[m] = tk.StringVar(self, value="連線中…")
            self.idn_var[m] = tk.StringVar(self, value="")
            dot = Dot(chip, size=12)
            dot.pack(side="left", padx=(0, 4))
            ttk.Label(chip, text=short, font=(self.fam, 10, "bold")).pack(side="left")
            ttk.Label(chip, text=f"（{role}）", style="U.Muted.TLabel").pack(side="left")
            ttk.Label(chip, textvariable=self.st_var[m], style="U.Muted.TLabel").pack(side="left", padx=(4, 0))
            self.rows[m] = type("Chip", (), {"dot": dot, "model": m})()
            self.Tip(chip, lambda m=m, s=short: (self.idn_var[m].get() or self.st_var[m].get() or s))
        # 測試主機（Windows w2agent／Linux u2agent）：開程式就背景自動連線（u2core.pclink，同 All in Test）
        self.host_chip = ttk.Frame(strip)
        self.host_chip.pack(side="left", padx=(0, 14))
        self.v_host_name = tk.StringVar(self, value="測試主機")
        self.st_var["Host"] = tk.StringVar(self, value="連線中…")
        hdot = Dot(self.host_chip, size=12)
        hdot.pack(side="left", padx=(0, 4))
        ttk.Label(self.host_chip, textvariable=self.v_host_name, font=(self.fam, 10, "bold")).pack(side="left")
        ttk.Label(self.host_chip, textvariable=self.st_var["Host"], style="U.Muted.TLabel").pack(side="left", padx=(4, 0))
        self.rows["Host"] = type("Chip", (), {"dot": hdot, "model": "Host"})()
        self.Tip(self.host_chip, self._host_tip_text)
        ttk.Button(strip, text="⚙ 位址…", style="U.Small.TButton", command=self._conn_dialog).pack(side="right")
        warn = ttk.Frame(body.conn)
        warn.pack(fill="x")
        for m, _s, _r in items:
            self.bg_warn[m] = tk.Label(warn, text="", fg=FAIL_C[0], bg=FAIL_C[1], font=(self.fam, 9), padx=5)

    def _conn_dialog(self):
        if getattr(self, "_conn_win", None) is not None:
            try:
                if self._conn_win.winfo_exists():
                    self._conn_win.deiconify()
                    self._conn_win.lift()
                    return
            except tk.TclError:
                pass
        w = tk.Toplevel(self)
        w.title("儀器位址")
        w.transient(self)
        w.geometry(f"{min(1400, self.winfo_screenwidth() - 80)}x{min(960, self.winfo_screenheight() - 80)}+40+20")
        self._conn_win = w
        for m, title in ((MASTER_DEF, TITLE_M[MASTER_DEF]), (SLAVE_DEF, TITLE_M[SLAVE_DEF]),
                         ("N6705", "Keysight N6705（ARB 電源）")):
            lf = ttk.LabelFrame(w, text=f" {title} ", padding=8)
            lf.pack(fill="x", padx=12, pady=4)
            r = ttk.Frame(lf)
            r.pack(fill="x")
            ttk.Label(r, text="VISA").pack(side="left")
            ttk.Entry(r, textvariable=self.v[f"addr_{m}"], width=56, font=("Consolas", 9)).pack(
                side="left", padx=6, fill="x", expand=True)
            ttk.Label(lf, textvariable=self.idn_var[m], style="U.Muted.TLabel").pack(anchor="w", pady=(4, 0))
            if self.demo:
                ttk.Button(lf, text="模擬拔 USB 5 s（示範）", style="U.Small.TButton",
                           command=lambda m=m: self.sim_unplug(m, 5.0)).pack(anchor="w", pady=(4, 0))
        ttk.Button(w, text="關閉", command=w.destroy).pack(pady=10)

    def bg_result(self, model, task, ok, msg=""):
        """背景工作（對時 / Auto scale…）結果：成功只寫紀錄；失敗 → 紀錄 ＋ ① 該台下方紅字"""
        self.log(f"[{model}] {task}：{'OK' if ok else '失敗'}{('　' + msg) if msg else ''}")
        lb = self.bg_warn.get(model)
        if lb is None:
            return
        if ok:
            lb.pack_forget()
        else:
            lb.configure(text=f"⚠ {task}失敗：{msg}")
            lb.pack(side="left", padx=(8, 0))

    def log(self, text):
        line = f"{_dt.datetime.now():%H:%M:%S}  {text}"
        if threading.current_thread() is not threading.main_thread():
            self.q_ui.put(("log_line", line))
            return
        self._log_line(line)

    def _log_line(self, line):
        """紀錄只寫檔（桌面\\scope waveform\\scope_wave_saver.log），畫面不放紀錄視窗"""
        try:
            d = os.path.join(os.path.expanduser("~"), "Desktop", "scope waveform")
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, "scope_wave_saver.log"), "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass

    # ------------------------------------------------------------------ ② N6705 ARB 設定
    # 2026-12-02 使用者：「改 CH3 不帶電壓，用人工去設定 ARB 或調整 POWER SUPPLY VOLTAGE，DEFAULT 0V」→ 標籤只寫通道
    ARB_CH_LABEL = {1: "CH1", 2: "CH2", 3: "CH3", 4: "CH4"}
    ARB_TPL_BTNS = (
        ("SV3", "Test ID 3", "Voltage ramp", "▲", "#1a7f37"),
        ("SV5", "Test ID 5", "Reset IC 階梯", "▤", "#8250df"),
        ("SV10", "Test ID 10", "Voltage margin", "≡", "#0969da"),
        ("SV11", "Test ID 11", "Instant ON/OFF", "⚡", "#0550ae"),
        ("SV12", "Test ID 12", "Brownout", "▼", "#bc4c00"),
        ("CUSTOM", "自訂 ARB", "N6705 全部形狀", "✎", "#0077B3"),
    )

    def _arb_card(self, f):
        """② 輸出通道（CH1／CH3，進階 CH2／CH4）＋ Test ID 3／5／10／11／12 或自訂 ARB（ArbPanel）。"""
        from . import arbtpl as T
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
        from matplotlib.figure import Figure
        self._T = T
        self._sv("arb_ch", "3")
        self._sv("arb_tpl", "SV3")
        self._arb_lb_by_ch = dict(self.ARB_CH_LABEL)
        self._sv("arb_lb", self._arb_lb_by_ch[3])
        for key, *_r in T.TEMPLATES:
            for k, _lbl, d, _u, _sw in T.FIELDS.get(key, []):
                self._sv(f"arb_{key}_{k}", d).trace_add("write", lambda *_: self._arb_changed())
        # -- 輸出通道
        chrow = ttk.Frame(f)
        chrow.pack(fill="x", pady=(2, 0))
        ttk.Label(chrow, text="輸出通道", style="Trig.TLabel").pack(side="left", padx=(0, 8))
        self.arb_ch_btns = {}
        for ch, sub in ((1, "CH1"), (3, "CH3")):
            self._arb_mk_ch_btn(chrow, ch, sub)
        self.arb_adv = ttk.Frame(chrow)
        for ch, sub in ((2, "CH2"), (4, "CH4")):
            self._arb_mk_ch_btn(self.arb_adv, ch, sub)
        self.btn_adv = ttk.Button(chrow, text="▸ CH2 / CH4", style="U.Small.TButton", command=self._tog_adv)
        self.btn_adv.pack(side="left", padx=(6, 0))
        ttk.Label(chrow, text="　標籤").pack(side="left", padx=(12, 0))
        ttk.Entry(chrow, textvariable=self.v["arb_lb"], width=12).pack(side="left", padx=4)
        # -- 電源手動（DC）：人工設定 N6705 輸出電壓，預設 0 V；開程式不動輸出
        pr = ttk.Frame(f)
        pr.pack(fill="x", pady=(6, 0))
        ttk.Label(pr, text="電源手動", style="Trig.TLabel").pack(side="left", padx=(0, 8))
        ttk.Label(pr, text="電壓").pack(side="left")
        ttk.Spinbox(pr, textvariable=self._sv("ps_volt", "0"), from_=0, to=60, increment=0.1, width=7,
                    font=("Consolas", 10)).pack(side="left", padx=(4, 2))
        ttk.Label(pr, text="V　限流").pack(side="left")
        ttk.Spinbox(pr, textvariable=self._sv("ps_curr", "5"), from_=0, to=20, increment=0.1, width=6,
                    font=("Consolas", 10)).pack(side="left", padx=(4, 2))
        ttk.Label(pr, text="A").pack(side="left")
        bset = ttk.Button(pr, text="⤒ 設定", style="U.Small.TButton", command=lambda: self.psu_dc(None))
        bset.pack(side="left", padx=(10, 0))
        self.Tip(bset, "停掉這個通道的 ARB（ABOR:TRAN）→ 設定電壓／限流，輸出狀態不變")
        bon = ttk.Button(pr, text="⏻ 輸出 ON", style="U.Small.TButton", command=lambda: self.psu_dc(True))
        bon.pack(side="left", padx=(6, 0))
        self.Tip(bon, "設定電壓／限流後打開輸出（選中的輸出通道）")
        ttk.Button(pr, text="輸出 OFF", style="U.Small.TButton", command=lambda: self.psu_dc(False)).pack(side="left", padx=(6, 0))
        self.v_ps_read = tk.StringVar(self, value="")
        ttk.Label(pr, textvariable=self.v_ps_read, font=("Consolas", 9), foreground="#0958d9").pack(side="left", padx=(10, 0))
        # -- 範本按鈕：5 個 Test ID ＋ 自訂
        bf = ttk.Frame(f)
        bf.pack(fill="x", pady=(8, 2))
        self.arb_tpl_btns = {}
        for key, title, sub, icon, col in self.ARB_TPL_BTNS:
            b = tk.Button(bf, text=f"{icon}  {title}\n{sub}", justify="center", font=(self.fam, 11, "bold"), width=12,
                          height=2, cursor="hand2", wraplength=150, bd=3, relief="raised",
                          command=lambda key=key: self._pick_tpl(key))
            b.pack(side="left", padx=3, pady=2, fill="x", expand=True)
            b._sel_color = col
            self.arb_tpl_btns[key] = b
        self.Tip(self.arb_tpl_btns["CUSTOM"], "不限 Test ID：Step／Ramp／Staircase／Pulse／Trapezoid／Sine／Exponential／"
                                              "User Defined（點表）／Constant Dwell／Sequence，參數同 N6705 前面板；"
                                              "可匯入／匯出 N6705 CSV、存預設集")
        # -- 依範本切換：Test ID 參數＋預覽 ／ 自訂 ArbPanel
        self.arb_body = ttk.Frame(f)
        self.arb_body.pack(fill="x")
        self.arb_tid = ttk.Frame(self.arb_body)
        self.arb_par = ttk.Frame(self.arb_tid)
        self.arb_par.pack(fill="x", pady=(4, 0))
        # -- case 表（2026-12-02 使用者：「這個不是很多個 test case」→ 每個 Test ID 的 case 一列，可勾選要跑哪些）
        cb_bar = ttk.Frame(self.arb_tid)
        cb_bar.pack(fill="x", pady=(4, 0))
        ttk.Label(cb_bar, text="Test case", style="Trig.TLabel").pack(side="left")
        self.v_case_sum = tk.StringVar(self, value="")
        ttk.Label(cb_bar, textvariable=self.v_case_sum, style="U.Muted.TLabel").pack(side="left", padx=(8, 0))
        ttk.Button(cb_bar, text="全不選", style="U.Small.TButton", command=lambda: self._case_all(False)).pack(side="right")
        ttk.Button(cb_bar, text="全選", style="U.Small.TButton", command=lambda: self._case_all(True)).pack(side="right", padx=4)
        # 2026-12-02 使用者：「每個 test case arb 可匯出編輯跟匯入」
        bi = ttk.Button(cb_bar, text="還原全部", style="U.Small.TButton", command=self._case_ovr_clear)
        bi.pack(side="right", padx=(4, 12))
        self.Tip(bi, "所有 case 的 ARB 改回 Test ID 定義（清掉匯入／編輯）")
        self.btn_case_imp = ttk.Button(cb_bar, text="⇧ 匯入 CSV…", style="U.Small.TButton", command=self._case_import)
        self.btn_case_imp.pack(side="right", padx=4)
        self.Tip(self.btn_case_imp, "選一個或多個 N6705 ARB CSV：檔名有 Case 編號（例 TestID11_Case03.csv）就套到那個 case；"
                                    "沒有編號時只選一個檔 → 套到目前點選的那一列")
        self.btn_case_exp = ttk.Button(cb_bar, text="⇩ 匯出 CSV…", style="U.Small.TButton", command=self._case_export)
        self.btn_case_exp.pack(side="right", padx=4)
        self.Tip(self.btn_case_exp, "每個 case 的 ARB 各存一個 N6705 CSV（TestID11_Case01.csv…），可用 Excel／記事本改點表後再匯入；"
                                    "雙擊一列 → 直接在對話框編輯那個 case")
        cols = ("run", "case", "cond", "point", "dur", "src", "stat")
        tbox, tv = TF.scrolled(self.arb_tid, columns=cols, show="headings", height=6, selectmode="browse",
                              fit_min={"stat": 150})
        for c, h, w, anc in (("run", "跑", 40, "center"), ("case", "Case", 50, "center"), ("cond", "條件", 200, "w"),
                             ("point", "Point", 170, "w"), ("dur", "ARB 長度 ms", 90, "e"), ("src", "ARB", 100, "center"),
                             ("stat", "進度", 150, "w")):
            tv.heading(c, text=h)
            tv.column(c, width=w, minwidth=140 if c == "stat" else 36, anchor=anc, stretch=c in ("cond", "point"))
        tv.tag_configure("off", foreground="#8C959F")
        tv.tag_configure("edit", background="#FFF8C5")
        # 12-04 使用者：「每個在跑 test case 沒有進度嗎?」→「進度」欄：▶ 跑中（已花時間、目前步驟）／✓ PASS／✗ FAIL
        tv.tag_configure("st_run", foreground=ERR_C[0], background=ERR_C[1])
        tv.tag_configure("st_pass", foreground=PASS_C[0])
        tv.tag_configure("st_fail", foreground=FAIL_C[0])
        tbox.pack(fill="x", pady=(2, 0))
        tv.bind("<Button-1>", self._case_click, add="+")
        tv.bind("<<TreeviewSelect>>", lambda _e: self._arb_changed())
        tv.bind("<Double-1>", self._case_dbl, add="+")
        self.tv_case = tv
        self._case_off = {}                               # tpl → 不跑的 case idx
        self._case_n = {}
        self._case_ovr = {}                               # tpl → {str(idx): ArbConfig.to_dict()}（匯入／編輯過的 case）
        self._case_stat = {}                              # tpl → {idx: (進度文字, tag)}（擷取中更新）
        self.fig_arb = Figure(figsize=(8.2, 1.7), dpi=96, facecolor="#FFFFFF")
        self.cv_arb = FigureCanvasTkAgg(self.fig_arb, self.arb_tid)
        self.cv_arb.get_tk_widget().pack(fill="x", pady=(4, 0))
        self.arb_custom = ttk.Frame(self.arb_body)
        self.arb_panel = None
        self._custom_pending = None
        # -- 共用：循環、結束後、沒觸發強制擷取
        r = ttk.Frame(f)
        r.pack(fill="x", pady=(6, 0))
        ttk.Label(r, text="循環").pack(side="left")
        ttk.Spinbox(r, textvariable=self._sv("arb_loops", "1"), from_=0, to=10000, width=5,
                    command=self._arb_changed).pack(side="left", padx=4)
        ttk.Label(r, text="次").pack(side="left")
        ttk.Label(r, text="　結束 / 停止 →").pack(side="left")
        ttk.Combobox(r, textvariable=self._sv("arb_end", "輸出 OFF"), values=["輸出 OFF", "維持最後電壓"], state="readonly",
                     width=11).pack(side="left", padx=4)
        cbf = ttk.Checkbutton(r, text="沒觸發也存波形＋Auto scale", variable=self._bv("arb_force", True))
        cbf.pack(side="left", padx=(12, 0))
        self.Tip(cbf, "ARB 跑完主沒觸發 → 主送 FRTR 強制擷取（輔沒跟也送），一樣存波形；存完兩台 Auto scale"
                      "（VIN 範圍 = 這組 ARB 最高電壓）。取消勾選 = 只記「未觸發」、不存波形")
        self.v["arb_loops"].trace_add("write", lambda *_: self._arb_changed())
        self.v_arb_sum = tk.StringVar(self, value="")
        ttk.Label(f, textvariable=self.v_arb_sum, font=(self.fam, 10, "bold"), foreground="#0958d9").pack(anchor="w", pady=(4, 0))
        self.v_arb_msg = tk.StringVar(self, value="")
        self.lb_arb_msg = ttk.Label(f, textvariable=self.v_arb_msg, foreground="#cf222e", justify="left")
        self.lb_arb_msg.pack(anchor="w")
        TF.autowrap(self.lb_arb_msg, pad=16)
        self._arb_job = None
        self._pick_tpl("SV3")
        self._style_ch_btns()

    def _tog_adv(self):
        if self.arb_adv.winfo_ismapped():
            self.arb_adv.pack_forget()
            self.btn_adv.configure(text="▸ CH2 / CH4")
        else:
            self.arb_adv.pack(side="left", before=self.btn_adv)
            self.btn_adv.configure(text="◂ 收合")

    def _arb_mk_ch_btn(self, parent, ch, title):
        b = tk.Button(parent, text=title, justify="center", font=(self.fam, 12, "bold"), width=12, height=1, cursor="hand2",
                      bd=3, relief="raised", command=lambda ch=ch: self._pick_ch(ch))
        b.pack(side="left", padx=3, pady=2)
        self.arb_ch_btns[ch] = b
        return b

    def _ch_name(self, ch):
        """「CH3 N6762A」（有讀到模組型號才加）"""
        m = getattr(self, "_mods", {}).get(int(ch))
        return f"CH{ch} {m}" if m else f"CH{ch}"

    def _set_mods(self, chans, mods):
        """N6705 連上後：輸出通道按鈕加模組型號（2026-12-02 使用者：「CH1/CH2/CH3/CH4 那個輸出，模組名也要有」）；
        沒插模組的通道標「無模組」"""
        self._mods = {int(c): str(m) for c, m in (mods or {}).items()}
        have = {int(c) for c in (chans or ())}
        for ch, b in getattr(self, "arb_ch_btns", {}).items():
            m = self._mods.get(ch) or ("無模組" if have and ch not in have else "")
            b.configure(text=f"CH{ch}\n{m}" if m else f"CH{ch}", height=2 if m else 1)
            tip = f"N6705 CH{ch}：{m}" + ("（SYST:CHAN:MOD?）" if m != "無模組" else "（沒插模組，不能輸出）") if m else f"N6705 CH{ch}"
            if getattr(b, "_tip", None) is not None:
                b._tip.text = tip
            elif getattr(self, "Tip", None) is not None:
                b._tip = self.Tip(b, tip)
        self._style_ch_btns()

    def _arb_sel_ch(self):
        try:
            return int(self.v["arb_ch"].get() or 3)
        except ValueError:
            return 3

    def _pick_ch(self, ch):
        prev = self._arb_sel_ch()
        self._arb_lb_by_ch[prev] = self.v["arb_lb"].get().strip() or self.ARB_CH_LABEL.get(prev, f"CH{prev}")
        self.v["arb_ch"].set(str(int(ch)))
        self.v["arb_lb"].set(self._arb_lb_by_ch.get(int(ch), self.ARB_CH_LABEL.get(int(ch), f"CH{ch}")))
        if self.arb_panel is not None:                    # 自訂 ARB 的 CH 跟著輸出通道
            try:
                self.arb_panel.v_ch.set(str(int(ch)))
            except Exception:  # noqa: BLE001
                pass
        self._style_ch_btns()
        self._arb_changed()

    def _pick_tpl(self, key, keep_slope=False):
        key = (key or "SV3").upper()
        if key not in self._T.TPL_NAME or key in ("NONE",):
            key = "SV3"
        self.v["arb_tpl"].set(key)
        if getattr(self, "tv_case", None) is not None:
            self.tv_case.selection_remove(*self.tv_case.selection())
        if not keep_slope:
            self._sync_trig_from_tpl()
        custom = key == "CUSTOM"
        if custom:
            self.arb_tid.pack_forget()
            self._ensure_panel()
            self.arb_custom.pack(fill="x", pady=(4, 0))
        else:
            self.arb_custom.pack_forget()
            self.arb_tid.pack(fill="x")
            self._arb_fields()
        self._style_tpl_btns()
        self._arb_changed()

    def _ensure_panel(self):
        """自訂 ARB：第一次選才建 ArbPanel（u2core.arbmodule；需要 Tk）"""
        if self.arb_panel is not None:
            return
        from u2core import arbmodule as AM
        # 12-02 使用者：DEFAULT 0V → 自訂 ARB 預設全部 0 V，電壓由人工設定
        cfg = AM.ArbConfig(channel=self._arb_sel_ch(), shape="TRAP", last_value=True, dc_value=0.0, name="自訂 ARB")
        cfg.params["TRAP"] = {"v0": 0.0, "v1": 0.0, "t0": 0.002, "t1": 0.001, "t2": 0.01, "t3": 0.001, "t4": 0.002}
        if self._custom_pending is not None:
            try:
                cfg = AM.ArbConfig.from_dict(self._custom_pending)
            except Exception:  # noqa: BLE001
                pass
        cfg.channel = self._arb_sel_ch()
        cfg.continuous = False
        # 形狀磚：ON-OFF-ON／OFF-ON-OFF 兩個常用 pattern ＋ N6705 前面板全部形狀（不限 Test ID）
        tiles = [("ONOFFON", "ON-OFF-ON", "PULS"), ("OFFONOFF", "OFF-ON-OFF", "PULS")] + \
            [(k, f"{en.split(' (')[0]} {zh.split('（')[0]}", k) for k, en, zh in AM.SHAPES if k != "NONE"]
        self.arb_panel = AM.ArbPanel(self.arb_custom, cfg=cfg, on_change=self._custom_changed, on_apply=None,
                                     preview_height=2.0, title="自訂 ARB", tiles=tiles,
                                     tiles_title="Arb 形狀（N6705 前面板 Arb Selection 全部）", layout="narrow")
        self.arb_panel.pack(fill="x")

    def _custom_changed(self, cfg):
        try:
            ch = int(cfg.channel)
            if ch != self._arb_sel_ch() and ch in (1, 2, 3, 4):
                self.v["arb_ch"].set(str(ch))
                self.v["arb_lb"].set(self._arb_lb_by_ch.get(ch, self.ARB_CH_LABEL.get(ch, f"CH{ch}")))
                self._style_ch_btns()
        except (TypeError, ValueError):
            pass
        self._arb_changed()

    def _custom_get(self):
        from u2core import arbmodule as AM
        if self.arb_panel is not None:
            return self.arb_panel.get()
        if self._custom_pending is not None:
            return AM.ArbConfig.from_dict(self._custom_pending)
        raise ValueError("自訂 ARB 還沒設定")

    def _custom_set(self, d):
        self._custom_pending = d
        if self.arb_panel is not None:
            from u2core import arbmodule as AM
            try:
                self.arb_panel.set_config(AM.ArbConfig.from_dict(d))
            except Exception:  # noqa: BLE001
                pass

    def _style_ch_btns(self):
        cur = self._arb_sel_ch()
        for ch, b in getattr(self, "arb_ch_btns", {}).items():
            sel = ch == cur
            col = self.head_c
            b.configure(bg=col if sel else "#f6f8fa", fg="#ffffff" if sel else "#1f2328",
                        relief="sunken" if sel else "raised", bd=4 if sel else 2,
                        font=(self.fam, 12, "bold") if sel else (self.fam, 12),
                        activebackground=col if sel else "#eaeef2", activeforeground="#ffffff" if sel else "#1f2328")

    def _style_tpl_btns(self):
        tpl = self.v["arb_tpl"].get()
        for key, b in getattr(self, "arb_tpl_btns", {}).items():
            sel = key == tpl
            col = getattr(b, "_sel_color", self.head_c)
            b.configure(bg=col if sel else "#f6f8fa", fg="#ffffff" if sel else "#1f2328",
                        relief="sunken" if sel else "raised", bd=4 if sel else 2,
                        font=(self.fam, 11, "bold") if sel else (self.fam, 11),
                        activebackground=col if sel else "#eaeef2", activeforeground="#ffffff" if sel else "#1f2328")

    def _arb_fields(self):
        T = self._T
        par = self.arb_par
        for w in par.winfo_children():
            w.destroy()
        tpl = self.v["arb_tpl"].get()
        for i, (k, lbl, _d, _u, sw) in enumerate(T.FIELDS.get(tpl, [])):
            r, c = divmod(i, 4)
            ttk.Label(par, text=lbl + ("　⇄逐 case" if sw else "")).grid(row=r * 2, column=c, sticky="w", padx=(0, 10))
            ttk.Entry(par, textvariable=self.v[f"arb_{tpl}_{k}"], width=30 if sw and len(_d) > 14 else 16 if sw else 9).grid(
                row=r * 2 + 1, column=c, sticky="w", padx=(0, 10), pady=(0, 4))
        for c in range(4):
            par.columnconfigure(c, weight=1)

    # ---- case 表
    def _case_fill(self):
        """依目前範本／參數重填 case 表（數量變了 → 勾選重設成全選）"""
        tv = getattr(self, "tv_case", None)
        if tv is None:
            return
        tpl = self.v["arb_tpl"].get()
        try:
            _t, p = self._arb_params()
            rows = self._T.case_rows(tpl, p)
        except Exception:  # noqa: BLE001
            rows = []
        if self._case_n.get(tpl) != len(rows):
            if self._case_n.get(tpl) is not None:
                self._case_ovr.pop(tpl, None)             # case 數量變了（換 Test ID 參數）→ 舊的匯入對不上，清掉
            self._case_n[tpl] = len(rows)
            self._case_off[tpl] = set()
        off = self._case_off.setdefault(tpl, set())
        sel = tv.selection()
        keep = sel[0] if sel else None
        tv.delete(*tv.get_children())
        stat = getattr(self, "_case_stat", {}).get(tpl, {})
        for idx, no, cond, pt, dur, ed in rows:
            st, stag = stat.get(idx, ("", ""))
            tags = (("off",) if idx in off else ()) + (("edit",) if ed else ()) + ((stag,) if stag else ())
            tv.insert("", "end", iid=str(idx), values=("☐" if idx in off else "☑", no, cond, pt,
                                                         "" if dur is None else f"{dur * 1e3:.1f}",
                                                         "✎ 已編輯" if ed else "Test ID 定義", st), tags=tags)
        if keep is not None and tv.exists(keep):
            tv.selection_set(keep)
        n = len(rows)
        ne = sum(1 for r in rows if r[5])
        self.v_case_sum.set(f"共 {n} 個，勾 {n - len(off & set(range(n)))} 個要跑" + (f"，{ne} 個 ARB 已編輯" if ne else "") +
                            "　（點「跑」欄切換；點一列看預覽；雙擊編輯 ARB）" if n else "")

    def _case_click(self, e):
        tv = self.tv_case
        if tv.identify_region(e.x, e.y) != "cell":
            return
        iid = tv.identify_row(e.y)
        if not iid:
            return
        if tv.identify_column(e.x) != "#1":
            if iid in tv.selection():                     # 再點一次已選的那列 → 取消，預覽回到全部 case
                tv.selection_remove(iid)
                self._arb_changed()
                return "break"
            return
        off = self._case_off.setdefault(self.v["arb_tpl"].get(), set())
        off.symmetric_difference_update({int(iid)})
        self._case_fill()
        self._arb_changed()
        return "break"

    def _case_all(self, on):
        tpl = self.v["arb_tpl"].get()
        n = self._case_n.get(tpl, 0)
        self._case_off[tpl] = set() if on else set(range(n))
        self._case_fill()
        self._arb_changed()

    def _case_selected(self, ns):
        """要跑的 case idx（全選 → 全部）"""
        off = self._case_off.get(self.v["arb_tpl"].get(), set())
        return [i for i in range(ns) if i not in off]

    def _arb_params(self):
        tpl = self.v["arb_tpl"].get()
        if tpl == "CUSTOM":
            return tpl, {"cfg": self._custom_get().to_dict()}
        p = {k: self.v[f"arb_{tpl}_{k}"].get() for k, *_r in self._T.FIELDS.get(tpl, [])}
        o = getattr(self, "_case_ovr", {}).get(tpl)
        if o and tpl in self._T.TESTIDS:
            p["override"] = dict(o)
        return tpl, p

    # ---- 每個 case 的 ARB：匯出／編輯／匯入（2026-12-02 使用者：「每個 test case arb 可匯出編輯跟匯入」）
    def _case_list(self):
        tpl, p = self._arb_params()
        return tpl, p, self._T.case_rows(tpl, p)

    def _case_export(self, folder=None):
        from tkinter import filedialog, messagebox
        from u2core import arbmodule as AM
        T = self._T
        tpl, p, rows = self._case_list()
        if not rows:
            return []
        d = folder or filedialog.askdirectory(parent=self, title="匯出每個 case 的 ARB CSV 到…")
        if not d:
            return []
        ch, out = self._arb_sel_ch(), []
        for idx, no, cond, pt, _dur, ed in rows:
            path = os.path.join(d, T.case_csv_name(tpl, no))
            note = os.path.splitext(T.case_csv_name(tpl, no))[0] + (" (edited)" if ed else "")   # N6705 CSV 只吃 ASCII
            AM.export_csv(T.build(tpl, p, ch=ch, idx=idx), path, note=note)
            out.append(path)
        self.log(f"⇩ 匯出 {len(out)} 個 case 的 ARB CSV → {d}")
        if folder is None:
            messagebox.showinfo("匯出 ARB", f"已匯出 {len(out)} 個檔案到\n{d}\n\n改好後按「⇧ 匯入 CSV…」選回來（檔名的 Case 編號對回去）",
                                parent=self)
        return out

    def _case_import(self, paths=None):
        from tkinter import filedialog, messagebox
        from u2core import arbmodule as AM
        T = self._T
        tpl, p, rows = self._case_list()
        if tpl not in T.TESTIDS or not rows:
            return 0
        ask = paths is None
        if ask:
            paths = filedialog.askopenfilenames(parent=self, title="匯入 case ARB CSV（可多選）",
                                                filetypes=[("N6705 ARB CSV", "*.csv"), ("全部", "*.*")])
        paths = list(paths or [])
        if not paths:
            return 0
        by_no = {int(r[1]): r[0] for r in rows}
        sel = self.tv_case.selection()
        ch, ok, bad = self._arb_sel_ch(), 0, []
        ovr = self._case_ovr.setdefault(tpl, {})
        for path in paths:
            no = T.case_no_from_name(path)
            idx = by_no.get(no) if no is not None else (int(sel[0]) if sel and len(paths) == 1 else None)
            if idx is None:
                bad.append(f"{os.path.basename(path)}：檔名沒有對得上的 Case 編號（先點一列再只選一個檔）")
                continue
            try:
                c, _iw = AM.import_csv(path, base=T.build(tpl, p, ch=ch, idx=idx))
                c.channel = ch
                err, _w = AM.validate(c)
                if err:
                    raise ValueError("；".join(err[:3]))
            except Exception as e:  # noqa: BLE001
                bad.append(f"{os.path.basename(path)}：{e}")
                continue
            ovr[str(idx)] = c.to_dict()
            ok += 1
        self.log(f"⇧ 匯入 {ok} 個 case ARB" + (f"，{len(bad)} 個失敗" if bad else ""))
        for b in bad:
            self.log(f"⚠ {b}")
        self._case_fill()
        self._arb_changed()
        self.autosave()
        if ask and bad:
            messagebox.showwarning("匯入 ARB", f"成功 {ok} 個，失敗 {len(bad)} 個：\n" + "\n".join(bad[:8]), parent=self)
        return ok

    def _case_ovr_clear(self, idx=None):
        tpl = self.v["arb_tpl"].get()
        if idx is None:
            self._case_ovr.pop(tpl, None)
        else:
            self._case_ovr.get(tpl, {}).pop(str(idx), None)
        self._case_fill()
        self._arb_changed()
        self.autosave()

    def _case_dbl(self, e):
        iid = self.tv_case.identify_row(e.y)
        if iid and self.tv_case.identify_column(e.x) != "#1":
            self._case_edit(int(iid))
            return "break"

    def _case_edit(self, idx):
        """雙擊一列 → 對話框（ArbPanel，同自訂 ARB）編輯這個 case 的 ARB；套用 → 存成這個 case 的覆寫"""
        from u2core import arbmodule as AM
        T = self._T
        tpl, p, rows = self._case_list()
        row = next((r for r in rows if r[0] == idx), None)
        if row is None or tpl not in T.TESTIDS:
            return None
        ch = self._arb_sel_ch()
        cfg = T.build(tpl, p, ch=ch, idx=idx)
        cfg.continuous = False
        w = tk.Toplevel(self)
        w.title(f"編輯 ARB — {T.TPL_NAME.get(tpl, tpl)} Case {row[1]}（CH{ch}）")
        w.transient(self)
        bar = ttk.Frame(w, padding=(10, 8))
        bar.pack(side="bottom", fill="x")                 # side=bottom 先 pack，才不會被面板擠掉
        ttk.Label(w, text=f"Case {row[1]}：{row[2]}" + (f"｜{row[3]}" if row[3] else ""), style="Trig.TLabel",
                  padding=(10, 8, 10, 0)).pack(side="top", anchor="w")
        pan = AM.ArbPanel(w, cfg=cfg, on_change=None, on_apply=None, preview_height=2.0,
                          title=f"Case {row[1]} ARB", layout="narrow")   # 預覽放下面、整寬：資訊列字才放得下
        pan.pack(side="top", fill="both", expand=True, padx=10)
        try:                                              # Test ID 的點表「備註」（例「ON t · Immediate after ON (1)」）要放得下
            pan.tree.column("note", width=240, minwidth=160)
        except (AttributeError, tk.TclError):
            pass

        def apply():
            try:
                c = pan.get()
                c.channel = ch
                err, _w = AM.validate(c)
                if err:
                    raise ValueError("；".join(err[:3]))
            except Exception as ex:  # noqa: BLE001
                from tkinter import messagebox
                messagebox.showerror("ARB 參數", str(ex), parent=w)
                return
            self._case_ovr.setdefault(tpl, {})[str(idx)] = c.to_dict()
            self.log(f"✎ Case {row[1]} ARB 已編輯")
            w.destroy()
            self._case_fill()
            self._arb_changed()
            self.autosave()

        def reset():
            w.destroy()
            self._case_ovr_clear(idx)
        ttk.Button(bar, text="取消", command=w.destroy).pack(side="right")
        ttk.Button(bar, text="還原 Test ID 定義", command=reset).pack(side="right", padx=6)
        ttk.Button(bar, text="✔ 套用到這個 case", style="Start.TButton", command=apply).pack(side="right")
        w._apply, w._reset, w._panel = apply, reset, pan
        self._case_win = w
        return w

    def _arb_cfg(self):
        """UI → Capture cfg["arb"]：只套用選中的那一個通道（每個 case 都驗證；有錯 → ValueError）"""
        from u2core import arbmodule as AM
        T = self._T
        ch = self._arb_sel_ch()
        tpl, p = self._arb_params()
        ns = T.n_sweep(tpl, p)
        run = self._case_selected(ns) if tpl != "CUSTOM" else [0]
        if not run:
            raise ValueError("case 表沒有勾任何一個要跑的 case")
        keep = None
        for idx in run:
            try:
                c = T.build(tpl, p, ch=ch, idx=idx)
            except Exception as e:  # noqa: BLE001
                raise ValueError(f"CH{ch} 參數：{e}") from e
            err, _w = AM.validate(c)
            if err:
                raise ValueError(f"CH{ch} {T.TPL_NAME[tpl]}：" + "；".join(err[:3]))
            keep = float(c.dc_value)
            if c.last_value:
                try:
                    _t, vv = T.preview(c)
                    keep = float(vv[-1]) if vv else keep
                except Exception:  # noqa: BLE001
                    pass
        lb = self.v["arb_lb"].get().strip() or self.ARB_CH_LABEL.get(ch, f"CH{ch}")
        return {"chans": [{"ch": ch, "label": lb, "tpl": tpl, "p": p, "keep_v": keep}], "sweep_mode": "each",
                "nsweep": len(run), "cases": run if len(run) < ns else [],
                "end": "keep" if self.v["arb_end"].get().startswith("維持") else "off"}

    def _arb_changed(self):
        if getattr(self, "_arb_job", None):
            try:
                self.after_cancel(self._arb_job)
            except Exception:  # noqa: BLE001
                pass
        self._arb_job = self.after(250, self._arb_preview)

    def _arb_preview(self):
        """Test ID：畫 case（多的只畫前 3＋後 3）；自訂：ArbPanel 自己有預覽，這裡只更新摘要"""
        self._arb_job = None
        try:
            self.autosave()                       # 12-04：參數改了就存（當掉／強制關也不會回到預設）
        except Exception:  # noqa: BLE001
            pass
        from u2core import arbmodule as AM
        T = self._T
        tpl = self.v["arb_tpl"].get()
        ch = self._arb_sel_ch()
        msgs, sums = [], []
        try:
            a = self._arb_cfg()
        except ValueError as e:
            a = None
            msgs.append(str(e))
        if tpl != "CUSTOM":
            fig = self.fig_arb
            fig.clear()
            ax = fig.add_subplot(111)
            from .mplfont import families
            fam = families(prefer=self.fam)
            col = {1: "#F2C744", 2: "#3BB273", 3: "#0E9BD8", 4: "#E0457B"}[ch]
            try:
                _t, p = self._arb_params()
                ns = T.n_sweep(tpl, p)
                self._case_fill()
                idxs = self._case_selected(ns) or list(range(ns))
                sel = self.tv_case.selection()
                focus = int(sel[0]) if sel else None
                if focus is not None and focus < ns:
                    idxs = [focus]                                         # 點了某一列 → 只畫那一個 case
                elif len(idxs) > 6:
                    idxs = idxs[:3] + idxs[-3:]
                for j, idx in enumerate(idxs):
                    tt, vv = T.preview(T.build(tpl, p, ch=ch, idx=idx))
                    ax.plot([x * 1e3 for x in tt], vv, lw=1.6 if j == 0 else 1.0, alpha=1.0 if j == 0 else 0.55,
                            ls="-" if j == 0 else "--", color=col,
                            label=T.sweep_label(tpl, p, idx) if j in (0, len(idxs) - 1) else None)
            except Exception as e:  # noqa: BLE001
                msgs.append(str(e))
            ax.set_xlabel("時間 (ms)　t = 0 → *TRG", family=fam, fontsize=8)
            ax.set_ylabel("V", fontsize=8)
            ax.grid(alpha=0.3)
            ax.tick_params(labelsize=7)
            if ax.lines:
                ax.legend(fontsize=7, loc="best", prop={"family": fam, "size": 7})
            TF.fig_margins(fig, bottom_px=36, top_px=8, left=0.07, right=0.99, top=0.95, bottom=0.2)
            self.cv_arb.draw_idle()
        if a is not None:
            try:
                c0 = T.build(a["chans"][0]["tpl"], a["chans"][0]["p"], ch=ch, idx=0)
                sums.append(f"CH{ch} {T.TPL_NAME[tpl]} · {AM.SHAPE_NAME.get(c0.shape, c0.shape)} · "
                            f"{AM.duration(c0) * 1e3:.1f} ms" + (f" × {c0.repeat}" if c0.repeat > 1 else "")
                            + (f" · {a['nsweep']} case" if a["nsweep"] > 1 else ""))
            except Exception:  # noqa: BLE001
                pass
            try:
                n = int(float(self.v["arb_loops"].get() or 0))
            except ValueError:
                n = 1
            tot = "直到 ■ 停止" if n <= 0 else f"{n * a['nsweep']} 次擷取"
            self.v_arb_sum.set("　".join(sums) + f"　→ {tot}")
        else:
            self.v_arb_sum.set("")
        self.v_arb_msg.set(("✗ " + "；".join(msgs)) if msgs else "")

    def psu_dc(self, output=None):
        """電源手動：選中通道 ABOR:TRAN → VOLT／CURR（→ OUTP ON／OFF）→ 讀回 MEAS:VOLT?（背景執行緒）"""
        from . import n6705 as N
        ch = self._arb_sel_ch()
        try:
            volt = float(self.v["ps_volt"].get() or 0)
            curr = float(self.v["ps_curr"].get() or 0)
        except ValueError:
            self.v_ps_read.set("✗ 電壓／限流不是數字")
            return
        if volt < 0 or curr < 0:
            self.v_ps_read.set("✗ 電壓／限流不能是負的")
            return
        if self.cap is not None and self.cap.running:
            self.v_ps_read.set("✗ 擷取中不能手動調電源（先 ■ 停止）")
            return
        if not (self.psu and self.psu.up):
            self.v_ps_read.set("✗ N6705 還沒連線")
            return
        self.v_ps_read.set("設定中…")

        def job():
            try:
                rb = self.psu.call(lambda d: N.set_dc(d, ch, volt, curr if curr > 0 else None, output))
                msg = f"CH{ch} {volt:g} V" + ("" if output is None else "，輸出 ON" if output else "，輸出 OFF") + \
                    (f"　讀回 {rb:.3f} V" if rb is not None else "")
                self.log(f"N6705 電源手動：{msg}")
                self.q_ui.put(("ps", msg))
            except Exception as e:  # noqa: BLE001
                self.q_ui.put(("ps", f"✗ {e}"))
        threading.Thread(target=job, daemon=True).start()

    def psu_abort(self):
        """⛔ N6705 安全中止：停止擷取 → ABOR:TRAN → OUTP OFF（選中的通道）"""
        from . import n6705 as N
        if self.cap is not None and self.cap.running:
            self.cap.stop()
        chans = [self._arb_sel_ch()]
        if not (self.psu and self.psu.up):
            self.log("⚠ N6705 斷線，無法送安全中止 — 請手動按 N6705 Output Off")
            self.v_status.set("⚠ N6705 斷線，無法送安全中止 — 請手動按 Output Off")
            return

        def job():
            try:
                self.psu.call(lambda d: N.abort(d, chans, output_off=True))
                self.log(f"⛔ N6705 安全中止：ABOR:TRAN → OUTP OFF（CH {chans}）")
            except Exception as e:  # noqa: BLE001
                self.log(f"✗ N6705 安全中止失敗：{e} — 請手動按 N6705 Output Off")
        threading.Thread(target=job, daemon=True).start()

    # ------------------------------------------------------------------ ③ 觸發＋擷取
    def _trigger(self, f):
        g = ttk.Frame(f)
        g.pack(fill="x")
        ttk.Label(g, text="MASTER（主）").grid(row=0, column=0, sticky="w")
        ttk.Combobox(g, textvariable=self.master_model, values=["8208HD", "6104B"], state="readonly", width=8).grid(
            row=0, column=1, sticky="w", padx=(6, 18))
        srcs = [f"C{i + 1}  {n}" for i, n in enumerate(NAMES[MASTER_DEF])]
        tsrc = next((s for s in srcs if s.split()[-1] == TRIG_NAME), srcs[-1])
        ttk.Label(g, text="觸發通道", style="Trig.TLabel").grid(row=0, column=2, sticky="w")
        cb_src = ttk.Combobox(g, textvariable=self._sv("trig_src", tsrc), values=srcs, state="readonly", width=12)
        cb_src.grid(row=0, column=3, sticky="w", padx=(6, 18))
        cb_src.bind("<<ComboboxSelected>>", self._on_trig_src)
        ttk.Label(g, text="準位", style="Trig.TLabel").grid(row=0, column=4, sticky="w")
        ttk.Spinbox(g, textvariable=self._sv("trig_level", f"{self._trig_vnom(TRIG_NAME) * 0.5:g}"), from_=-50, to=50, increment=0.01,
                    width=7).grid(row=0, column=5, sticky="w", padx=(6, 2))
        ttk.Label(g, text="V").grid(row=0, column=6, sticky="w")
        ttk.Label(g, text="斜率", style="Trig.TLabel").grid(row=1, column=0, sticky="w", pady=(6, 0))
        sf = ttk.Frame(g)
        sf.grid(row=1, column=1, columnspan=6, sticky="w", pady=(6, 0), padx=(6, 0))
        sv = self._sv("trig_slope", "EITHER")
        self._trig_slope_user = False
        for txt, val in (("↑ Rising", "POS"), ("↓ Falling", "NEG"), ("↕ Either", "EITHER")):
            ttk.Radiobutton(sf, text=txt, value=val, variable=sv,
                            command=lambda: setattr(self, "_trig_slope_user", True)).pack(side="left", padx=(0, 14))
        tdivs = ["0.0001", "0.0005", "0.001", "0.002", "0.005", "0.01", "0.02", "0.05", "0.1", "0.5", "1"]
        # 12-04 使用者：「master:2.0ms;slave:10ms」→ 主、輔各自的時基
        for tag, kt, kd, dt, dd in (("主", "tdiv", "delay", "0.002", "-0.003"), ("輔", "tdiv_s", "delay_s", "0.01", "0.03")):
            ttk.Label(sf, text=f"　{tag} T/div").pack(side="left")
            ttk.Combobox(sf, textvariable=self._sv(kt, dt), values=tdivs, width=7).pack(side="left", padx=(2, 0))
            ttk.Label(sf, text="s Delay").pack(side="left")
            ttk.Entry(sf, textvariable=self._sv(kd, dd), width=8).pack(side="left", padx=(2, 0))
            ttk.Label(sf, text="s").pack(side="left")
        self._sv("trig_mode", "SINGLE")
        b = ttk.Button(sf, text="⤒ 套用到兩台", style="U.Small.TButton", command=self.write_trigger)
        b.pack(side="left", padx=(14, 0))
        b2 = ttk.Button(sf, text="⇩ 讀回儀器設定", style="U.Small.TButton", command=self.read_hv)
        b2.pack(side="left", padx=(6, 0))
        self.Tip(b2, "示波器目前的時基（T/div、Delay）讀回填進這裡，兩台各通道 V/div／Offset 記住（強制擷取後還原成這組，不做 Auto scale）。"
                     "開程式連上時也會自動讀一次")
        self.Tip(b, "寫入兩台的時基（T/div、Delay）＋主觸發（通道／準位／斜率）＋主 Aux Out → 輔 EXT 同步；"
                    "不動通道、V/div。每次擷取前也會自動套用主觸發")
        r = ttk.Frame(f)
        r.pack(fill="x", pady=(8, 0))
        ttk.Label(r, text="▶ 只擷取 次數").pack(side="left")
        sp = ttk.Spinbox(r, textvariable=self._sv("cap_n", "10"), from_=0, to=100000, width=7)
        sp.pack(side="left", padx=4)
        self.Tip(sp, "0 = 一直到 ■ 停止")
        ttk.Label(r, text="　等觸發逾時").pack(side="left")
        e = ttk.Entry(r, textvariable=self._sv("cap_to", "0"), width=6)
        e.pack(side="left", padx=4)
        self.Tip(e, "0 = 一直等；逾時 → 重新 arm 同一個序號（ARB 模式逾時 = ARB 長度 + 1 s，不用這個）")
        ttk.Label(r, text="s").pack(side="left")
        r2 = ttk.Frame(f)
        r2.pack(fill="x", pady=(6, 0))
        ttk.Label(r2, text="存到").pack(side="left")
        ttk.Entry(r2, textvariable=self._sv("folder", os.path.join(os.path.expanduser("~"), "Desktop", "scope waveform")),
                  width=40).pack(side="left", padx=4, fill="x", expand=True)
        ttk.Button(r2, text="…", width=3, command=self._pick_folder).pack(side="left")
        ttk.Label(r2, text="　前綴").pack(side="left")
        ttk.Entry(r2, textvariable=self._sv("prefix", "DUT1"), width=12).pack(side="left", padx=4)
        r3 = ttk.Frame(f)
        r3.pack(fill="x", pady=(4, 0))
        ttk.Label(r3, text="波形資料").pack(side="left")
        for k, txt, d in (("trc", "原始 .trc", True), ("csv", "CSV", True), ("npz", "NPZ", False)):
            ttk.Checkbutton(r3, text=txt, variable=self._bv(f"fmt_{k}", d)).pack(side="left", padx=(8, 0))
        r4 = ttk.Frame(f)
        r4.pack(fill="x", pady=(6, 0))
        self.pb = ttk.Progressbar(r4, mode="determinate", length=240, maximum=10)
        self.pb.pack(side="left")
        self._cap_last = "—"
        self.v_prog = tk.StringVar(self, value="待命")
        ttk.Label(r4, textvariable=self.v_prog, font=(self.fam, 10, "bold"), foreground="#0958d9").pack(side="left", padx=8)

    def _pick_folder(self):
        from tkinter import filedialog
        d = filedialog.askdirectory(parent=self, initialdir=self.v["folder"].get() or os.path.expanduser("~"))
        if d:
            self.v["folder"].set(d)

    def _arb_vtop(self):
        """這組 ARB 的最高電壓（V）；算不出來 → 0"""
        try:
            tpl, p = self._arb_params()
            return float(self._T.vmax(tpl, p) or 0.0)
        except Exception:  # noqa: BLE001
            return 0.0

    def _trig_vnom(self, name):
        """觸發通道的「滿幅」：VIN／VBUS 跟 ARB 最高電壓走（PJ2 M.2 = 3.3 V、PCIe 卡 = 12 V），其他用標稱"""
        if name in ("VIN", "VBUS"):
            vt = self._arb_vtop() if hasattr(self, "_T") and "arb_tpl" in getattr(self, "v", {}) else 0.0
            if vt > 0:
                return vt
        return VNOM.get(name, 0) or 0.0

    def _trig_src_name(self):
        parts = self.v["trig_src"].get().split()
        return parts[-1] if len(parts) >= 2 else ""

    def _on_trig_src(self, _e=None):
        """換觸發通道 → 準位改成該通道滿幅的 50 %（VIN = ARB 最高電壓的 50 %）"""
        vnom = self._trig_vnom(self._trig_src_name())
        if vnom:
            self.v["trig_level"].set(f"{vnom * 0.5:g}")

    def _sync_trig_level(self):
        """觸發在 VIN／VBUS：準位不在 ARB 範圍 5–95 % 內（例 VIN 從 12 V 換成 3.3 V、舊設定的 RSTn 0.9 V）→ 改成 50 %"""
        nm = self._trig_src_name()
        if nm not in ("VIN", "VBUS") or "trig_level" not in self.v:
            return
        top = self._trig_vnom(nm)
        if top <= 0:
            return
        try:
            lv = float(self.v["trig_level"].get())
        except ValueError:
            lv = -1.0
        if not (0.05 * top <= lv <= 0.95 * top):
            self.v["trig_level"].set(f"{top * 0.5:g}")
            if hasattr(self, "log"):
                self.log(f"主觸發 {nm} 準位 {lv:g} V 不在 ARB 0–{top:g} V 的 5–95 % → 改 {top * 0.5:g} V")

    def _sync_trig_from_tpl(self):
        """斜率跟 Test ID 走（3、5 = Either；10、11、12 = Falling）；自訂 ARB 不改；使用者改過斜率則不覆蓋。
        觸發在 VIN 時，準位也跟 ARB 電壓檢查一次"""
        try:
            self._sync_trig_level()
        except Exception:  # noqa: BLE001
            pass
        if getattr(self, "_trig_slope_user", False) or "trig_slope" not in self.v:
            return
        sl = self._T.TID_SLOPE.get(self.v["arb_tpl"].get())
        if sl:
            self.v["trig_slope"].set(sl)

    def _trig_text(self):
        return f"觸發：主 {self.v['trig_src'].get().split()[0]} {self.v['trig_slope'].get()} {self.v['trig_level'].get()} V → Aux Out → 輔 EXT"

    def _legend(self):
        return ("輔：" + "  ".join(f"C{i + 1} {n}" for i, n in enumerate(NAMES[SLAVE_DEF]))
                + "　｜　主：" + "  ".join(f"C{i + 1} {n}" for i, n in enumerate(NAMES[MASTER_DEF]))
                + f"　｜　主 {self.v['tdiv'].get()} s/div  Delay {self.v['delay'].get()} s"
                + f"　輔 {self.v['tdiv_s'].get()} s/div  Delay {self.v['delay_s'].get()} s")

    def _read_hv(self, m, dev, puts=None):
        """示波器目前的設定 → UI：V/div／Offset 記在 self.scope_vhold[m]（強制擷取後還原）；主、輔各自的 T/div、Delay，
        主的觸發通道／準位／斜率填進 ③。puts=list → UI 更新先收著（開始擷取前同步讀回用），否則丟給 q_ui"""
        from . import settings as ST
        post = puts.append if puts is not None else (lambda f: self.q_ui.put(("call", f)))
        units = {i + 1: "A" for i, nm in enumerate(NAMES[m]) if nm in UNIT_A}
        rows = [r for r in ST.read_vdiv(dev.q, m, units) if r.get("vdiv")]
        if not hasattr(self, "scope_vhold"):
            self.scope_vhold = {}
        self.scope_vhold[m] = rows
        self._vhold_time = time.strftime("%Y-%m-%d %H:%M:%S")
        post(self.autosave)                              # 12-04：讀回的 H/V 存檔（All in Test tool 吃最後設定）
        msg = "V " + "、".join(f"C{r['ch']} {r['vdiv']:g}/div" for r in rows)
        td = ST._num(dev.q("TIME_DIV?"))
        dl = ST._num(dev.q("TRIG_DELAY?"))
        if td:
            kt, kd = ("tdiv", "delay") if m == self.master_model.get() else ("tdiv_s", "delay_s")

            def put(td=td, dl=dl, kt=kt, kd=kd):
                self.v[kt].set(f"{td:g}")
                if dl is not None:
                    self.v[kd].set(f"{dl:g}")
            post(put)
            msg = f"H {td:g} s/div、Delay {dl if dl is not None else '?'} s；" + msg
        if m == self.master_model.get():
            try:
                sel = str(dev.q("TRIG_SELECT?")).upper()
                mt = re.search(r"\bC(\d)\b", sel)
                if mt:
                    c = int(mt.group(1))
                    lv = ST._num(dev.q(f"C{c}:TRIG_LEVEL?"))
                    sl = ST.slope_q(dev.q, c)

                    def put_t(c=c, lv=lv, sl=sl):
                        src = next((x for x in self._trig_srcs() if x.split()[0] == f"C{c}"), None)
                        if src:
                            self.v["trig_src"].set(src)
                        if lv is not None:
                            self.v["trig_level"].set(f"{lv:g}")
                        if sl in ("POS", "NEG", "EITHER"):
                            self.v["trig_slope"].set(sl)
                            self._trig_slope_user = True
                    post(put_t)
                    msg = f"觸發 C{c} {sl} {lv if lv is not None else '?'} V；" + msg
            except Exception:  # noqa: BLE001
                pass
        return True, msg

    def _trig_srcs(self):
        return [f"C{i + 1}  {n}" for i, n in enumerate(NAMES[MASTER_DEF])]

    def _read_back_now(self):
        """▶ 開始前：同步讀回兩台目前設定 → 立刻套進 UI（人工在示波器上調好的才不會被 UI 舊值蓋掉）"""
        puts = []
        for m in (MASTER_DEF, SLAVE_DEF):
            ln = self.links.get(m)
            if ln is None or not getattr(ln, "up", False):
                continue
            try:
                ok, msg = ln.call(lambda d, m=m: self._read_hv(m, d, puts))
                self.log(f"▶ 開始前讀回 {m}：{msg}")
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ 開始前讀回 {m} 失敗：{type(e).__name__}: {e}")
        for f in puts:
            try:
                f()
            except Exception:  # noqa: BLE001
                pass

    def read_hv(self):
        """⇩ 讀回兩台：示波器目前 H/V → UI（T/div、Delay、記住各通道 V/div）"""
        for m in (MASTER_DEF, SLAVE_DEF):
            ln = self.links.get(m)
            if ln is None or not ln.up:
                continue

            def job(m=m, ln=ln):
                try:
                    ok, msg = ln.call(lambda d: self._read_hv(m, d))
                except Exception as e:  # noqa: BLE001
                    ok, msg = False, str(e)
                self._bg(m, "讀回 H/V", ok, msg)
            threading.Thread(target=job, daemon=True).start()

    def write_trigger(self):
        """⤒ 套用到兩台：時基＋主觸發＋同步（settings.write_trigger；重連後重新套用）"""
        from . import settings as ST
        try:
            lv = float(self.v["trig_level"].get())
            tbs = {k: {"tdiv": float(self.v[kt].get() or 0) or None, "delay": float(self.v[kd].get() or 0)}
                   for k, kt, kd in (("master", "tdiv", "delay"), ("slave", "tdiv_s", "delay_s"))}
        except ValueError as e:
            self.bg_result(self.master_model.get(), "套用觸發", False, f"數字不對：{e}")
            return
        trig = {"src": self.v["trig_src"].get().split()[0], "level": lv, "slope": self.v["trig_slope"].get(),
                "mode": self.v["trig_mode"].get()}
        for m in (MASTER_DEF, SLAVE_DEF):
            role = "master" if m == self.master_model.get() else "slave"
            cfg = {"role": role, "trig": trig, "timebase": tbs[role]}

            def job(m=m, cfg=cfg):
                try:
                    bad = self.links[m].call(lambda d: [] if d.sim else ST.write_trigger(d.w, d.q, cfg["role"], cfg["trig"],
                                                                                         cfg["timebase"]))
                except Exception as e:  # noqa: BLE001
                    self._bg(m, "套用觸發", False, str(e))
                    return
                self.last_trig[m] = cfg
                self._bg(m, "套用觸發", not bad, "；".join(bad) if bad else "時基 / 觸發 / 主輔同步")
            threading.Thread(target=job, daemon=True).start()

    # ------------------------------------------------------------------ ④ 自動認碟（測試主機 agent NVMe rescan）
    def _nvme_card(self, f):
        """2026-12-02 使用者：「這裡用 w2agent」「OS 自動連線」→ 不再填 SSH 主機／帳密：測試主機由 u2core.pclink
        開程式背景自動連（ETH 優先 → USB 序列，Token 配對；跟 All in Test 同一份設定），Windows 走 w2agent、Linux 走 u2agent。"""
        row = ttk.Frame(f)
        row.pack(fill="x")
        ttk.Checkbutton(row, text="啟用自動認碟（測試主機 NVMe rescan）", variable=self._bv("nvme_on", False),
                        command=self._nvme_toggle).pack(side="left")
        self._os_row_build(f)
        self.nvme_box = ttk.Frame(f)
        # 2026-12-02 使用者：「認碟後，碟機資訊 show 在空白地方」→ 設定列靠左，右邊空白放碟機資訊
        nl = ttk.Frame(self.nvme_box)
        nl.pack(side="left", fill="y", anchor="n")
        self._nvme_info_build(self.nvme_box)
        r = ttk.Frame(nl)
        r.pack(fill="x", pady=(4, 0))
        ttk.Label(r, text="測試主機").pack(side="left")
        self.v_host_line = tk.StringVar(self, value="連線中…")
        ttk.Label(r, textvariable=self.v_host_line, font=(self.fam, 10, "bold"), foreground="#0958d9").pack(side="left", padx=(6, 12))
        b = ttk.Button(r, text="↻ 立刻 rescan", style="U.Small.TButton", command=self._nvme_now)
        b.pack(side="left")
        self.Tip(b, "Windows（w2agent）：@rescan（pnputil /scan-devices）→ nvme list ＋ @nvme_link；"
                    "Linux（u2agent）：echo 1 > /sys/bus/pci/rescan → nvme list ＋ lspci link。結果在右欄 NVMe 認碟")
        b2 = ttk.Button(r, text="配對／帳密…", style="U.Small.TButton", command=self._host_pair)
        b2.pack(side="left", padx=(6, 0))
        self.Tip(b2, "測試主機還沒有 Token 時配對一次（Win11：免密碼配對或系統管理員帳密；Linux：SSH 帳密讀 Token）。"
                     "配對結果存在 All in Test 共用設定，兩邊程式共用")
        b3 = ttk.Button(r, text="⏻ 重開主機…", style="U.Small.TButton", command=self._host_reboot_now)
        b3.pack(side="left", padx=(6, 0))
        self.Tip(b3, "用 PS_ON# USB 繼電器把測試主機斷電再開機（繼電器設定跟 All in Test 共用：通道／接法同 SPOR）；"
                     "DUT 的 VIN 不動。主機回來後會自動 rescan")
        r1 = ttk.Frame(nl)
        r1.pack(fill="x", pady=(6, 0))
        self.cb_nvme_auto = ttk.Checkbutton(r1, text="ARB／上電擷取後自動 rescan 判定", variable=self._bv("nvme_auto", True),
                                            command=self._nvme_auto_changed)
        self.cb_nvme_auto.pack(side="left")
        for lab, key, d, w, unit in (("　等", "nvme_settle", "3", 4, "s"), ("　逾時", "nvme_timeout", "15", 4, "s"),
                                     ("　重試", "nvme_retries", "2", 3, "次"), ("　列舉等", "nvme_wait", "2", 4, "s")):
            ttk.Label(r1, text=lab).pack(side="left")
            ttk.Entry(r1, textvariable=self._sv(key, d), width=w).pack(side="left", padx=2)
            ttk.Label(r1, text=unit).pack(side="left")
        rg = ttk.Frame(nl)
        rg.pack(fill="x", pady=(4, 0))
        cg = ttk.Checkbutton(rg, text="開始前、每個 case 後都要認到 NVMe 才跑", variable=self._bv("nvme_gate", True))
        cg.pack(side="left")
        self.Tip(cg, "按 ⚡ ARB＋擷取 後先 rescan，認到才跑第一個 case（認不到 → 不開始，N6705 不動）；"
                     "每個 case 跑完：沒認到（掉盤／降速…）就一直 rescan，認到才跑下一個 case；"
                     "超過「最多等」還認不到 → 看右邊的選項：繼續下一個 case（記 FAIL）或停止（波形保留、N6705 輸出不關，留現場）")
        ttk.Label(rg, text="　最多等").pack(side="left")
        ttk.Entry(rg, textvariable=self._sv("nvme_gate_s", "120"), width=5).pack(side="left", padx=2)
        ttk.Label(rg, text="s，認不到 →").pack(side="left")
        cf = ttk.Combobox(rg, textvariable=self._sv("nvme_gate_fail", GATE_FAIL[0]), values=GATE_FAIL, state="readonly", width=16)
        cf.pack(side="left", padx=2)
        self.Tip(cf, "ramp 太慢 DUT 可能就認不到 NVMe：選「記 FAIL、繼續」可以一次跑完所有 case 找出界線；"
                     "「停止（留現場）」= 第一個認不到的 case 就停，N6705 輸出不關")
        rr = ttk.Frame(nl)
        rr.pack(fill="x", pady=(4, 0))
        crb = ttk.Checkbutton(rr, text="認不到 → PS_ON 繼電器重開測試主機再認", variable=self._bv("nvme_reboot", True))
        crb.pack(side="left")
        self.Tip(crb, "2026-12-04 實機：主機重開後第一次斷電再上電認得回來，第二次 rescan 就救不回來。"
                      "勾選：開始前認不到 → 重開主機再認；case 後超過「最多等」還認不到（且選「記 FAIL、繼續」）"
                      "→ 這個 case 記 FAIL，重開主機讓下一個 case 從乾淨狀態開始")
        re_ = ttk.Frame(nl)
        re_.pack(fill="x", pady=(4, 0))
        cre = ttk.Checkbutton(re_, text="每個 case 完 → PS_ON 重開主機再跑下一個 ARB", variable=self._bv("nvme_reboot_each", True))
        cre.pack(side="left")
        self.Tip(cre, "2026-12-04 使用者：「每次完一個 test case，就重開機上下一個 arb，不然會有 VBUS 存在 1 V 問題」。"
                      "Host 開著時 PERST#／CLKREQ#／PEWAKE# 經 DUT 端 pull-up 反灌 VBUS 約 1 V，DUT 沒真的斷電。"
                      "勾選：每個 case 結束（最後一個除外）→ PS_ON 放開、主機斷電期間 DUT VIN 放電到 0 V → 主機開機連回 → 下一個 ARB")
        r2 = ttk.Frame(nl)
        r2.pack(fill="x", pady=(4, 0))
        ttk.Label(r2, text="預期 link").pack(side="left")
        cb = ttk.Combobox(r2, textvariable=self._sv("nvme_expect", "Gen5 x4"), width=10,
                          values=["", "Gen5 x4", "Gen4 x4", "Gen3 x4", "Gen4 x2", "Gen3 x2"])
        cb.pack(side="left", padx=4)
        self.Tip(cb, "預設 Gen5 x4（12-04 使用者：正常要 Gen5 4 lane），低於就判降速 / 降寬 FAIL；"
                      "空白 = 以第一次認盤 OK 的 link 當基準")
        ttk.Checkbutton(r2, text="掉盤時停止", variable=self._bv("nvme_stop_drop", False)).pack(side="left", padx=(14, 0))
        c2 = ttk.Checkbutton(r2, text="rescan 前先 remove", variable=self._bv("nvme_remove", False))
        c2.pack(side="left", padx=(14, 0))
        self.Tip(c2, "rescan 前先 remove 舊裝置（較抓得到掉盤）；系統碟／使用中的 NVMe 不會移除（w2agent 會擋）")
        self.v_nvme_hint = tk.StringVar(self, value="")
        ttk.Label(nl, textvariable=self.v_nvme_hint, style="U.Muted.TLabel").pack(anchor="w", pady=(4, 0))
        # 預設關閉：不 pack nvme_box（收合不留空白）

    def _os_row_build(self, f):
        """2026-12-05 使用者：「Scope PS 這個 UI 把雙 OS 設定加進去」「Linux Windows 切換設定」
        → 測試主機雙系統（同一顆開機碟 Linux＋Win11）切換：直接用 All in Test 的 u2core.osswitch.row
        （目前 OS、下次開機 Linux／Win11、設為預設 OS、切換並重開、Win11 狀態…），跟 All in Test 同一份元件、同一個 pclink。
        擷取中不能切；切換中不能開始擷取。不管有沒有啟用自動認碟都顯示。"""
        self.os_row = None
        try:
            from u2core import osswitch, pclink
            L = self.pclink if self.pclink is not None else pclink.get(self)
            busy = lambda: bool(self.cap is not None and self.cap.running)   # noqa: E731
            S = _HostS(L.S, busy, tk.BooleanVar(self, value=bool(self.demo)))
            box = ttk.Frame(f)
            box.pack(fill="x", pady=(6, 2))
            self.os_row = osswitch.row(box, S)
            self.os_row.pack(fill="x")
            # 12-05 使用者：「然後把 Windows 更新也加入」→ 跟 All in Test「Windows 效能工具 → Windows Update」同一個面板
            bwu = ttk.Button(self.os_row.btn_col, text="Windows 更新…", width=14, command=self._win_update_open)
            bwu.pack(side="left", padx=(6, 0))
            self.btn_winupd = bwu
            self.Tip(bwu, "Win11 測試主機的 Windows Update（All in Test 同一個面板）：\n"
                          "① 開始轉送（測試主機不能上網時，經中控 PC 連 Microsoft 更新網域）→ ② 檢查更新 → ③ 安裝勾選的 → 需要時重新開機。\n"
                          "只給 Win11（w2agent，乙太網連線）；擷取中不能開")
            self._os_btn_tick()
            self.Tip(self.os_row.cur_label, "目前連著的測試主機 OS（w2agent = Win11、u2agent = Linux）；"
                                            "切換後同一個 IP、Token 依 OS 自動換，④ 認碟跟著新 OS 走")
        except Exception as e:  # noqa: BLE001
            ttk.Label(f, text=f"⚠ 測試主機 OS 切換載入失敗（u2core.osswitch）：{e}", style="U.Muted.TLabel").pack(anchor="w")

    def _os_btn_tick(self):
        """Windows 更新鈕：只有連著 Win11（w2agent）、沒有擷取、沒在切 OS 時能按"""
        b = getattr(self, "btn_winupd", None)
        if b is None:
            return
        try:
            from u2core import osswitch
            ok = (not self.demo and osswitch.current_os(self.pclink) == "windows"
                  and not (self.cap is not None and self.cap.running) and not self._os_switching())
            b.state(["!disabled"] if ok else ["disabled"])
            self.after(1500, self._os_btn_tick)
        except tk.TclError:
            pass
        except Exception:  # noqa: BLE001
            self.after(1500, self._os_btn_tick)

    def _win_update_open(self):
        """Windows 更新視窗：All in Test 的 lrc_win/win_update_ui.WinUpdatePanel，接到同一條 pclink（win11host.WinLink）"""
        w = getattr(self, "_wu_win", None)
        if w is not None:
            try:
                w.deiconify()
                w.lift()
                return
            except tk.TclError:
                self._wu_win = None
        if self.cap is not None and self.cap.running:
            self.v_status.set("✗ 擷取中不能做 Windows 更新")
            return
        try:
            import lrc_win  # noqa: F401  （把 console 模組資料夾加到 sys.path）
            import win11host
            import win_update_ui
            L = self.pclink
            link = win11host.WinLink(get_link=lambda: L)
            if not link.is_windows():
                self.v_status.set("✗ Windows 更新只給 Win11 測試主機：先切到 Win11（w2agent 連上）")
                return
            w = tk.Toplevel(self)
            w.title("測試主機 Windows 更新（Win11 · w2agent）")
            w.geometry("980x620")
            box = ttk.Frame(w, padding=8)
            box.pack(fill="both", expand=True)
            logbox = tk.Text(box, height=6, wrap="word")

            def say(t):
                try:
                    logbox.insert("end", f"{time.strftime('%H:%M:%S')}  {t}\n")
                    logbox.see("end")
                except tk.TclError:
                    pass
                self.log(f"Windows 更新：{t}")
            app = win11host._AppShim(w, link, getattr(L, "S", None), say=say)
            app.link = link
            panel = win_update_ui.WinUpdatePanel(box, app, say=say)
            logbox.pack(side="bottom", fill="x", pady=(6, 0))      # 記錄先排在最下面（不被 expand 的面板擠成 0 高）
            panel.pack(fill="both", expand=True)

            def close():
                try:
                    panel.shutdown()                                # 停止轉送 → w2agent 還原測試主機 proxy
                except Exception:  # noqa: BLE001
                    pass
                self._wu_win = None
                w.destroy()
            w.protocol("WM_DELETE_WINDOW", close)
            self._wu_win, self._wu_panel, self._wu_close = w, panel, close
        except Exception as e:  # noqa: BLE001
            self.v_status.set(f"✗ Windows 更新開不起來：{type(e).__name__}: {e}")
            self.log(f"⚠ Windows 更新開不起來：{type(e).__name__}: {e}")

    def _os_switching(self):
        try:
            return bool(self.os_row is not None and self.os_row.os_state.get("busy"))
        except Exception:  # noqa: BLE001
            return False

    def _nvme_info_build(self, parent):
        """④ 右邊：碟機資訊（型號／序號／韌體／容量／Link／BDF／裝置；判定上色）。認碟前顯示提示。"""
        box = tk.Frame(parent, bg="#FFFFFF", highlightthickness=1, highlightbackground="#D0D7DE")
        box.pack(side="left", fill="both", expand=True, padx=(16, 0), pady=(4, 0))
        hd = tk.Frame(box, bg="#FFFFFF")
        hd.pack(fill="x", padx=8, pady=(4, 0))
        tk.Label(hd, text="碟機資訊", font=(self.fam, 10, "bold"), fg="#0077B3", bg="#FFFFFF").pack(side="left")
        self.v_nvme_info_t = tk.StringVar(self, value="")
        tk.Label(hd, textvariable=self.v_nvme_info_t, font=(self.fam, 9), fg="#57606A", bg="#FFFFFF").pack(side="right")
        self.nvme_info = tk.Frame(box, bg="#FFFFFF")
        self.nvme_info.pack(fill="both", expand=True, padx=8, pady=(2, 6))
        self._nvme_info_show([], None, None)

    def _nvme_info_show(self, rows, res, err):
        from . import nvmehost as NH
        f = getattr(self, "nvme_info", None)
        if f is None:
            return
        for w in f.winfo_children():
            w.destroy()
        val = ("Consolas", 10)
        self._nvme_last = (rows, res, err)
        osr = NH.os_rows(getattr(self, "_host_os", None))
        if osr:                                           # 作業系統（2026-12-02 使用者：「作業系統資訊也要 show」）
            of = tk.Frame(f, bg="#F6F8FA")
            of.grid(row=0, column=0, sticky="we", pady=(0, 4))
            for j, (k, v) in enumerate(osr):             # 一列一項：值太長（CPU、版本）也不會被切掉
                tk.Label(of, text=k, font=(self.fam, 9), fg="#57606A", bg="#F6F8FA", anchor="w").grid(
                    row=j, column=0, sticky="w", padx=(4, 8))
                tk.Label(of, text=v, font=val, fg="#24292f", bg="#F6F8FA", anchor="w").grid(
                    row=j, column=1, sticky="w")
            of.columnconfigure(1, weight=1)
            f = tk.Frame(f, bg="#FFFFFF")
            f.grid(row=1, column=0, sticky="we")
        if err:
            tk.Label(f, text=f"認碟失敗：{err}", font=(self.fam, 10), fg=FAIL_C[0], bg="#FFFFFF", anchor="w",
                     justify="left", wraplength=520).grid(row=0, column=0, sticky="w")
            self.v_nvme_info_t.set(_dt.datetime.now().strftime("%H:%M:%S"))
            return
        segs = NH.info_rows(rows, res)
        if not segs:
            msg = "尚未認碟（按「↻ 立刻 rescan」或跑 ARB 後自動 rescan）" if res is None else "沒找到 NVMe"
            tk.Label(f, text=msg, font=(self.fam, 10), fg="#57606A" if res is None else FAIL_C[0], bg="#FFFFFF",
                     anchor="w").grid(row=0, column=0, sticky="w")
            self.v_nvme_info_t.set("" if res is None else _dt.datetime.now().strftime("%H:%M:%S"))
            return
        r = 0
        for i, kv in enumerate(segs):
            if len(segs) > 1:
                tk.Label(f, text=f"#{i + 1}", font=(self.fam, 9, "bold"), fg="#0077B3", bg="#FFFFFF").grid(
                    row=r, column=0, sticky="w", pady=(4 if i else 0, 0))
                r += 1
            for j, (k, v) in enumerate(kv):            # 一列一項（容量、Link 字比較長）
                fg, bg = "#24292f", "#FFFFFF"
                if k == "判定":
                    ok = str(v).startswith("OK")
                    fg, bg = (PASS_C if ok else FAIL_C)
                tk.Label(f, text=k, font=(self.fam, 9), fg="#57606A", bg="#FFFFFF", anchor="w").grid(
                    row=r + j, column=0, sticky="w", padx=(4, 8))
                tk.Label(f, text=v, font=val, fg=fg, bg=bg, anchor="w").grid(row=r + j, column=1, sticky="w")
            r += len(kv)
        self.v_nvme_info_t.set(_dt.datetime.now().strftime("%H:%M:%S") + (f"　共 {len(segs)} 顆" if len(segs) > 1 else ""))

    def _host_os_fetch(self, host=None):
        """背景讀測試主機作業系統（連上時讀一次；換主機／重連再讀）→ q_ui ("hostos", d)"""
        if getattr(self, "_host_os_busy", False):
            return
        self._host_os_busy = True
        L, demo = self.pclink, self.demo

        def job():
            from . import nvmehost as NH
            d = {}
            try:
                d = NH.host_os(host or (NH.SimHost() if demo else NH.agent_host(L)))
            except Exception:  # noqa: BLE001
                d = {}
            self.q_ui.put(("hostos", d))
        threading.Thread(target=job, daemon=True).start()

    def _host_os_show(self, d):
        self._host_os_busy = False
        if not d:
            return
        self._host_os = d
        self.log("測試主機 OS：" + "，".join(f"{k} {v}" for k, v in __import__(
            "scope_wave_saver.nvmehost", fromlist=["x"]).os_rows(d)))
        last = getattr(self, "_nvme_last", None)
        self._nvme_info_show(*(last or ([], None, None)))

    def _host_up(self):
        if self.demo:
            return True
        L = self.pclink
        try:
            return L is not None and L.linux_state() == "ok"
        except Exception:  # noqa: BLE001
            return False

    def _nvme_auto_changed(self):
        if not hasattr(self, "v_nvme_hint"):
            return
        if not self._host_up():
            self.v_nvme_hint.set("測試主機還沒連上：開機完成後會自動連線（w2agent／u2agent）；第一次請按「配對／帳密…」")
        elif self.v["nvme_auto"].get():
            self.v_nvme_hint.set("ARB 每個 case 跑完／上電擷取後，背景 rescan → 判定（OK／掉盤／降速／降寬）寫進 summary.csv、TestID_結果.csv")
        else:
            self.v_nvme_hint.set("只手動 ↻ rescan")

    def _nvme_toggle(self, start=True):
        on = bool(self.v["nvme_on"].get())
        if on:
            self.nvme_box.pack(fill="x")
            self._nvme_ensure_tab()
            self._nvme_auto_changed()
            if start and self.demo:
                self.after(50, self._nvme_now)
        else:
            self.nvme_box.pack_forget()
            self._nvme_drop_tab()

    def _nvme_ensure_tab(self):
        if self.nvme_tab is not None:
            return
        from . import nvmehost as NH
        pf = self._right_card("nvme", "NVMe 認碟", default_open=True, weight=1.0)
        self.v_nvme_line = tk.StringVar(self, value="尚未 rescan")
        self.lb_nvme_line = tk.Label(pf, textvariable=self.v_nvme_line, font=(self.fam, 10, "bold"), fg="#24292f",
                                     bg="#FFFFFF", anchor="w", justify="left", padx=6, pady=2)
        self.lb_nvme_line.pack(fill="x")
        TF.autowrap(self.lb_nvme_line, pad=30)               # 一行放不下就換行（不切字）
        tbox, tv = TF.scrolled(pf, columns=NH.COLS, show="headings", height=4)
        for c in NH.COLS:
            tv.heading(c, text=NH.COL_ZH[c])
            tv.column(c, width=120 if c != "capacity" else 200, anchor="w", stretch=True)
        tbox.pack(fill="both", expand=True, pady=(4, 0))
        for tag, bg, fg in (("WARN", "#fff8c5", "#7d4e00"), ("FAIL", FAIL_C[1], FAIL_C[0]), ("PASS", PASS_C[1], PASS_C[0])):
            tv.tag_configure(tag, background=bg, foreground=fg)
        self.tv_nvme = tv
        self.nvme_tab = pf

    def _nvme_drop_tab(self):
        if self.nvme_tab is None:
            return
        c = self.right_stack.by_key("nvme")
        if c is not None:
            if c.win is not None:
                c.dock()
            self.right_stack.remove("nvme")
            self.folds.pop("nvme", None)
            try:
                c.destroy()
            except tk.TclError:
                pass
        self.nvme_tab = None
        self.tv_nvme = None

    def _nvme_fill(self, drives):
        """drives = list（手動 rescan）／{"error":..}／自動 rescan 結果 dict（有 "result" 與 "drives"）"""
        from . import nvmehost as NH
        res = drives if isinstance(drives, dict) and "result" in drives else None
        rows = (res.get("drives") or []) if res else drives if isinstance(drives, list) else []
        err = drives.get("error") if isinstance(drives, dict) and not res else None
        self._nvme_info_show(rows, res if res is not None else ({} if not err else None), err)
        if self.nvme_tab is None:
            return
        text, _tip, vd = NH.homepage_line(rows, err, res)
        tv = self.tv_nvme
        tv.delete(*tv.get_children())
        for d in rows:
            tv.insert("", "end", values=tuple(d.get(k, "") or "—" for k in NH.COLS), tags=(vd,) if vd else ())
        self.v_nvme_line.set(text)
        fg, bg = {"PASS": PASS_C, "FAIL": FAIL_C, "WARN": ("#7d4e00", "#fff8c5")}.get(vd, ("#24292f", "#FFFFFF"))
        self.lb_nvme_line.configure(fg=fg, bg=bg)
        if err:
            self.log(f"⚠ NVMe：{err}")

    @staticmethod
    def _nvme_res_text(res):
        if not isinstance(res, dict) or "result" not in res:
            return ""
        t = f"認盤 {res['result']}" if res["result"] == "OK" else res["result"]
        return f"{t}　找到 {res.get('found', 0)} 顆　link {res.get('link') or '—'}" + \
            (f"（基準 {res['baseline']}）" if res.get("baseline") else "") + \
            (f"　{res['detail']}" if res.get("detail") and res["result"] != "OK" else "")

    def _nvme_now(self):
        if not self.v["nvme_on"].get():
            return
        try:                                              # Tk 變數只在主執行緒讀
            wait = float(self.v["nvme_wait"].get() or 2)
        except ValueError:
            wait = 2.0
        L, demo = self.pclink, self.demo

        def job():
            from . import nvmehost as NH
            try:
                h = NH.SimHost() if demo else NH.agent_host(L)
                rows, note = NH.rescan_and_list(h, wait_s=wait)
                self.q_ui.put(("nvme", rows, note))
            except Exception as e:  # noqa: BLE001
                self.q_ui.put(("nvme", {"error": str(e)}, str(e)))
        threading.Thread(target=job, daemon=True).start()

    # ---- 測試主機重開（PS_ON# USB 繼電器；2026-12-04 使用者：「你可以透過 PS_ON relay 去讓主機重開」）
    def _host_reboot_fn(self):
        """→ fn(log, stop_evt) → (成功, 說明)；沒有測試主機連線 → None"""
        if self.demo:
            def sim(log, stop_evt, during_off=None):
                log("⏻（示範）PS_ON 重開測試主機")
                if during_off is not None:
                    m = during_off()
                    if m:
                        log(m)
                return True, "（示範）測試主機重開完成"
            return sim
        L = self.pclink
        if L is None:
            return None
        from . import hostpower as HP
        return lambda log, stop_evt, during_off=None: HP.reboot(L.S, L.linux_state, log=log, stop_evt=stop_evt,
                                                                during_off=during_off)

    def _host_reboot_now(self):
        """⏻ 重開主機…：確認後背景重開，回來自動 rescan"""
        from tkinter import messagebox
        if self.cap is not None and self.cap.running:
            self.v_status.set("擷取中不能手動重開主機（認碟關卡會自動重開）")
            return
        fn = self._host_reboot_fn()
        if fn is None:
            self.v_status.set("✗ 測試主機自動連線沒有啟動，不能重開")
            return
        if not messagebox.askyesno("重開測試主機", "用 PS_ON# USB 繼電器把測試主機斷電再開機？\n"
                                   "（DUT 的 VIN 不動；主機上沒存的資料會不見）", parent=self):
            return
        self.v_status.set("⏻ 測試主機重開中…")

        def job():
            ok, msg = fn(self.log, None)
            self.log(("✓ " if ok else "✗ ") + msg)
            self.q_ui.put(("status", ("✓ " if ok else "✗ ") + msg))
            if ok:
                self.q_ui.put(("call", self._nvme_now))
        threading.Thread(target=job, daemon=True).start()

    # ---- 測試主機（u2core.pclink：Windows w2agent／Linux u2agent，開程式自動連線）
    def _host_start(self):
        """實機：拿 All in Test 共用的 pclink（設定在 %APPDATA%/U2TestSuite/shared.json）→ 背景自動連線。示範：不連。"""
        if self.demo:
            self.v_host_name.set("Linux · 模擬")
            self.st_var["Host"].set("")
            self.rows["Host"].dot.set(PASS_C[0])
            self.v_host_line.set("模擬測試主機（示範）")
            self.after(200, self._host_os_fetch)
            return
        try:
            from u2core import pclink
            L = pclink.get(self)
            L.S.sim.set(False)
            L.S.any_running = lambda: False          # 擷取中也要自動重連（DUT 斷電不影響測試主機）
            self.pclink = L
            L.auto_connect(self)
            L.start_autolink()
        except Exception as e:  # noqa: BLE001
            self.pclink = None
            self.st_var["Host"].set(f"⚠ 無法啟動自動連線：{str(e).splitlines()[0][:80] if str(e) else type(e).__name__}")
            self.log(f"⚠ 測試主機自動連線啟動失敗：{type(e).__name__}: {e}")
            return
        self.after(500, self._host_tick)

    def _host_text(self):
        L = self.pclink
        try:
            from u2core import agenticon as AI
            return AI.chip_text(L)
        except Exception:  # noqa: BLE001
            st = L.linux_state() if L is not None else "off"
            return {"ok": "測試主機已連線", "lost": "測試主機斷線（重新連線中）"}.get(st, "測試主機未連線")

    def _host_tick(self):
        """每秒更新 ① 測試主機燈與 ④ 主機列（主執行緒；只讀 pclink 狀態，不做 I/O）"""
        L = self.pclink
        if L is None:
            return
        try:
            st = L.linux_state()
            txt = self._host_text()
            self.v_host_name.set(txt.split(" · ")[0] if st == "ok" else "測試主機")
            self.st_var["Host"].set({"ok": txt.partition(" · ")[2], "lost": "⚠ 斷線，重新連線中"}.get(st, "等開機／自動連線中…"))
            self.rows["Host"].dot.set(PASS_C[0] if st == "ok" else FAIL_C[0] if st == "lost" else "#8C959F")
            try:
                where = L.where()
            except Exception:  # noqa: BLE001
                where = ""
            self.v_host_line.set(txt + (f"　{where}" if st == "ok" and where else ""))
            if st != getattr(self, "_host_last", None):
                self._host_last = st
                if st == "ok":
                    self._host_os_fetch()                  # 連上（含重連／換主機）→ 讀作業系統資訊
                else:
                    self._host_os = None
                self.log(f"測試主機：{txt}" + (f"（{where}）" if where else ""))
                self._nvme_auto_changed()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.after(1000, self._host_tick)
        except tk.TclError:
            pass

    def _host_tip_text(self):
        if self.demo:
            return "示範：模擬測試主機"
        L = self.pclink
        if L is None:
            return "測試主機自動連線沒有啟動（找不到 All in Test 的 u2core.pclink）"
        try:
            note = getattr(L, "autolink_note", "") or ""
            return f"{self._host_text()}\n{L.where()}" + (f"\n{note}" if note else "") + \
                "\n開程式自動連線：ETH 優先 → USB 序列；設定與 Token 跟 All in Test 共用"
        except Exception:  # noqa: BLE001
            return self._host_text()

    def _host_pair(self):
        if self.demo or self.pclink is None:
            return
        try:
            from u2core import pclink
            L = self.pclink
            pclink.ssh_once_dialog(L, L.cfg().get("agent_net_host") or "")
        except Exception as e:  # noqa: BLE001
            self.v_status.set(f"✗ 配對視窗開不起來：{e}")

    def _nvme_cfg(self):
        if not self.v["nvme_on"].get():
            return {}
        try:
            wait = float(self.v["nvme_wait"].get() or 2)
        except ValueError:
            wait = 2.0
        host = "模擬測試主機" if self.demo else self._host_text()
        if not self.demo and self.pclink is not None:
            try:
                host += f"（{self.pclink.where()}）"
            except Exception:  # noqa: BLE001
                pass
        return {"on": True, "sim": bool(self.demo), "agent": self.pclink, "host": host, "wait_s": wait,
                # 勾「認到才跑」就一定要 rescan（不然沒勾「自動 rescan 判定」時認碟關卡會整個被跳過）
                "auto": bool(self.v["nvme_auto"].get() or self.v["nvme_gate"].get()), "settle_s": self.v["nvme_settle"].get(),
                "timeout_s": self.v["nvme_timeout"].get(), "retries": self.v["nvme_retries"].get(),
                "expect": self.v["nvme_expect"].get().strip(), "stop_on_drop": bool(self.v["nvme_stop_drop"].get()),
                "remove_first": bool(self.v["nvme_remove"].get()),
                "gate": bool(self.v["nvme_gate"].get()), "gate_s": self.v["nvme_gate_s"].get(),
                "reboot": self._host_reboot_fn() if self.v["nvme_reboot"].get() else None,
                "reboot_each": self._host_reboot_fn() if self.v["nvme_reboot_each"].get() else None,
                "gate_fail": "stop" if self.v["nvme_gate_fail"].get() == GATE_FAIL[1] else "next",
                "pre": bool(self.v["nvme_gate"].get()),     # 12-02：開始前也先認碟
                "host_os": dict(getattr(self, "_host_os", None) or {}),   # 報告「測試主機」段：作業系統等
                "fail_rate": getattr(self, "_nvme_fail_rate", 0.0), "sim_seq": getattr(self, "_nvme_sim_seq", "")}

    # ------------------------------------------------------------------ 右欄：兩台實圖 ＋ 擷取結果
    def _right_card(self, key, title, default_open=True, weight=1.0):
        from .foldui import FoldCard
        c = FoldCard(self.right_stack, key, title, store=self.ui_store, default_open=default_open,
                     tip=getattr(self, "Tip", None))
        self.right_stack.add(c, weight=weight)
        self.folds[key] = c
        return c.body

    def _monitor(self, body):
        from .foldui import SashStack
        try:
            body.right_nb.pack_forget()
        except tk.TclError:
            pass
        stack = SashStack(body.right, store=self.ui_store, group="right", defaults={"shots": 3.0, "railt": 1.6, "nvme": 1.0})
        stack.pack(fill="both", expand=True, padx=(6, 0))
        self.right_stack = stack
        rf = self._right_card("shots", "波形／實機畫面／PJ2 設計對照", default_open=True, weight=3.4)
        tb = ttk.Frame(rf)
        tb.pack(fill="x")
        # 2026-12-02 使用者：「這個 UI 要把整個 waveform 放至整個頁面，正確觀察區域（auto scale）」
        # 「WR8208 那支 GitHub 程式有這個波形呈現功能」→ 預設看 PC 畫的波形（waveview）；實機畫面切換看
        self.v_view = tk.StringVar(self, value="波形")
        self.view_btns = {}
        for key, txt in (("波形", "〰 波形"), ("實機", "📷 實機畫面"), ("設計", "📐 PJ2 設計對照")):
            b = tk.Button(tb, text=txt, font=(self.fam, 10, "bold"), bd=2, relief="raised", cursor="hand2", padx=10,
                          command=lambda key=key: self._pick_view(key))
            b.pack(side="left", padx=(0, 4))
            self.view_btns[key] = b
        ttk.Label(tb, text="　更新").pack(side="left")
        ttk.Combobox(tb, textvariable=self._sv("shot_every", "1 s"), values=["手動", "0.5 s", "1 s", "2 s", "5 s"],
                     state="readonly", width=6).pack(side="left", padx=2)
        cb_live = ttk.Checkbutton(tb, text="即時更新", variable=self._bv("live", True))
        cb_live.pack(side="left", padx=6)
        self.Tip(cb_live, "📷 實機畫面每隔「更新」秒讀一次兩台 SCREEN_DUMP；擷取中自動暫停")
        from .waveview import WaveView
        self.wave = WaveView(rf, fam=self.fam, tip=self.Tip)
        # 2026-12-03 使用者：「把 PJ2 each Vol mean／rail-rail 時序／SS time 帶入 UI 說明（用圖片表示方便與實際對照）」
        self.design_box = tk.Frame(rf, bg="#FFFFFF")
        self.design_img = tk.Label(self.design_box, bg="#FFFFFF", anchor="n")
        self.design_img.pack(fill="both", expand=True)
        self._design_src = None
        self.design_box.bind("<Configure>", lambda _e: self.after_idle(self._fit_design))
        self.Tip(self.view_btns["設計"], "PJ2-GW3T84P（M.2 3.3 V）設計：每個 rail 的電壓 typ／min–max、RT5147 POR 上電時間槽（以 CORE 開始為 0）、"
                                        "soft-start；擷取後疊上實測（虛線）並列實測穩定平均 V、開始時間、SS 對照。"
                                        "設計值讀 Autotest_tool（dut_power M.2 設計表、u2core.designspec），非正式規格")
        self.shot_box = ttk.Frame(rf)
        hd = tk.Frame(self.shot_box, bg=self.head_c)
        hd.pack(fill="x", pady=(4, 0))
        self.lb_head = tk.Label(hd, text="", bg=self.head_c, fg="white", font=(self.fam, 10, "bold"), anchor="w", justify="left")
        self.lb_head.pack(side="left")
        TF.autowrap(self.lb_head, pad=16, siblings=True)
        self.shot_area = tk.Frame(self.shot_box, bg="#000000")
        self.shot_area.pack(fill="both", expand=True)
        here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
        self.shots = {m: {"src": os.path.join(here, f"placeholder_{m}.png")} for m in (SLAVE_DEF, MASTER_DEF)}
        self.stack_lab = tk.Label(self.shot_area, bg="#000000", bd=0, highlightthickness=0)
        self.stack_lab.grid(row=0, column=0, sticky="nsew")
        self.shot_area.columnconfigure(0, weight=1)
        self.shot_area.rowconfigure(0, weight=1)
        self.stack_tk = None
        self.shot_area.bind("<Configure>", lambda _e: self.after_idle(self._fit_shots))
        self._pick_view("波形")
        self._rail_card(self._right_card("railt", "Rail 時序整理（Rise／Fall time、Δt，平均）", default_open=True, weight=1.6))
        # 2026-12-02 使用者：「擷取結果 這個可以刪了，不用在 UI show」→ 不放卡片；文字照記（不 pack），報告／資料夾不變
        self.saved_txt = tk.Text(self, font=("Consolas", 9), height=6, relief="flat", wrap="none")
        self._head_text()
        self.after(50, self._fit_shots)

    def _rail_card(self, f):
        """2026-12-02 使用者：「再多一個表格整理：各 rail rise/fall time/each rail delta time, mean」
        每次擷取後更新：本次值＋這次連續擷取的平均（ms）；完整的平均／最小／最大／次數存 rail_時序整理.csv"""
        from . import railstat as RS
        from .rails import kind
        tb = ttk.Frame(f)
        tb.pack(fill="x")
        ttk.Label(tb, text="Δt 參考").pack(side="left")
        refs = [n for m in (SLAVE_DEF, MASTER_DEF) for n in NAMES[m] if kind(n) != "current"]
        cb = ttk.Combobox(tb, textvariable=self._sv("ref", "VIN"), values=refs, state="readonly", width=8)
        cb.pack(side="left", padx=4)
        self.Tip(cb, "Δt = 該 rail 上／下電時間（高門檻穿越；RSTn／BUSPG 用邏輯門檻）− 參考 rail。改了下一次開始擷取生效")
        self.v_rail_note = tk.StringVar(self, value="電壓 V、時間 ms；每組「本次｜平均」；Rise／Fall = 10 % ↔ 90 %；擷取後更新")
        lb_rn = ttk.Label(tb, textvariable=self.v_rail_note, style="U.Muted.TLabel", justify="left")
        lb_rn.pack(side="left", padx=8)
        TF.autowrap(lb_rn, pad=16, siblings=True)           # 右欄窄（非 1920 寬）時換行，不切字
        tbox, tv = TF.scrolled(f, columns=RS.COLS, show="headings", height=8)
        for c, h in zip(RS.COLS, RS.HEAD):
            tv.heading(c, text=h)
            tv.column(c, width=52, minwidth=40, anchor="w" if c in ("rail", "示波器") else "e", stretch=True)
        tv.tag_configure("SLV", background="#F3FAFD")
        tbox.pack(fill="both", expand=True, pady=(4, 0))
        self.tv_rail = tv

    def _rail_fill(self, rows, n_up=None, n_dn=None):
        tv = self.tv_rail
        tv.delete(*tv.get_children())
        for r in rows or []:
            tv.insert("", "end", values=list(r[:1]) + [r[1].replace(" ", "")] + list(r[2:]), tags=("SLV",) if r[1].startswith("輔") else ())
        if n_up is not None:
            self.v_rail_note.set(f"電壓 V、時間 ms；上電 {n_up}、下電 {n_dn} 次；Δt 對 {self.cap.cfg.get('ref', 'VIN') if self.cap else 'VIN'}；"
                                 "最小／最大 → rail_時序整理.csv")

    def _head_text(self):
        sl = {"POS": "↑", "NEG": "↓", "EITHER": "↕"}.get(self.v["trig_slope"].get(), "")
        self.lb_head.configure(text=f"  上：輔 SLAVE HDO6104B（EXT）　／　下：主 MASTER 8208HD（{self.v['trig_src'].get()} {sl} "
                                    f"{self.v['trig_level'].get()} V）" + ("　示意圖（未連實機）" if self.demo else ""))

    def _pick_view(self, key):
        """右上：〰 波形（PC 畫、整頁自動縮放）／📷 實機畫面（兩台 SCREEN_DUMP）／📐 PJ2 設計對照（圖）"""
        self.v_view.set(key)
        boxes = {"波形": self.wave, "實機": self.shot_box, "設計": self.design_box}
        for k, b in boxes.items():
            if k != key:
                b.pack_forget()
        boxes[key].pack(fill="both", expand=True, pady=(4, 0))
        wave = key != "實機"
        if key == "設計":
            if not self._design_src:
                self._design_make()
            self.after_idle(self._fit_design)
        for k, b in self.view_btns.items():
            sel = k == key
            b.configure(bg=self.head_c if sel else "#f6f8fa", fg="#ffffff" if sel else "#1f2328",
                        relief="sunken" if sel else "raised", activebackground=self.head_c if sel else "#eaeef2")
        if not wave:
            self.after_idle(self._fit_shots)

    def _design_make(self):
        """還沒擷取 → 只畫設計（存到設定資料夾）"""
        from . import designref as DR
        try:
            import tempfile
            self._design_src = DR.png(os.path.join(tempfile.gettempdir(), "ScopeWaveSaver_PJ2設計對照.png"),
                                      title="（還沒擷取：只有設計值）")
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ PJ2 設計對照圖：{type(e).__name__}: {e}")

    def _fit_design(self):
        """設計對照圖縮放到框（等比例）"""
        p = self._design_src
        w, h = self.design_box.winfo_width(), self.design_box.winfo_height()
        if not p or not os.path.isfile(p) or w < 50 or h < 50:
            return
        try:
            from PIL import Image, ImageTk
            im = Image.open(p)
            k = min(w / im.width, h / im.height)
            im = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)
            self._design_tk = ImageTk.PhotoImage(im)
            self.design_img.configure(image=self._design_tk)
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ PJ2 設計對照圖顯示：{type(e).__name__}: {e}")

    def _wave_show(self, d):
        """擷取完成 → 波形檢視（輔在上、主在下；名稱、單位照通道設定）"""
        waves = d.get("waves") or {}
        traces = []
        for m in (SLAVE_DEF, MASTER_DEF):
            for i in range(NCH[m]):
                w = waves.get((m, i + 1))
                if w is None:
                    continue
                nm = NAMES[m][i]
                traces.append((nm, "A" if nm in UNIT_A else "V", w[0], w[1]))
        if traces:
            self.wave.set_waves(traces, title=f"#{d.get('seq', '')} {d.get('time', '')}")

    def _fit_shots(self):
        from PIL import Image, ImageTk
        from . import composite as CP
        W, H = max(self.shot_area.winfo_width(), 100), max(self.shot_area.winfo_height(), 100)
        try:
            s_ = Image.open(self.shots[SLAVE_DEF]["src"]).convert("RGB")
            m_ = Image.open(self.shots[MASTER_DEF]["src"]).convert("RGB")
        except OSError:
            return
        im = CP.stack(s_, m_, SLAVE_DEF, MASTER_DEF, legend="", tags=("輔 SLAVE", "主 MASTER"))
        im = im.crop((0, 34, im.width, im.height))
        k = min(W / im.width, H / im.height)
        im = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)
        self.stack_tk = ImageTk.PhotoImage(im)
        self.stack_lab.configure(image=self.stack_tk)

    def save_dir(self):
        base = self.v["folder"].get().strip()
        if not base or not os.path.isdir(os.path.dirname(base.rstrip("\\/")) or "."):
            base = os.path.join(os.path.expanduser("~"), "Desktop", "scope waveform")
        name = "_".join(x for x in (self.v["prefix"].get().strip(), _dt.datetime.now().strftime("%Y%m%d_%H%M%S")) if x)
        return os.path.join(base, name)

    def do_save(self, folder=None):
        """📷 存上下實圖：上下無縫一張 ＋ 兩台原始實圖"""
        import shutil
        from . import composite as CP
        d = folder or self.save_dir()
        os.makedirs(d, exist_ok=True)
        sp, mp = self.shots[SLAVE_DEF]["src"], self.shots[MASTER_DEF]["src"]
        out = os.path.join(d, f"畫面_{CP.LAYOUTS['stack']}.png")
        CP.save(out, "stack", sp, mp, right=self._trig_text(), legend=self._legend(), slave_model=SLAVE_DEF, master_model=MASTER_DEF)
        saved = [out]
        for m, role in ((SLAVE_DEF, "輔"), (MASTER_DEF, "主")):
            dst = os.path.join(d, f"{role}_{m}_實圖.png")
            shutil.copyfile(self.shots[m]["src"], dst)
            saved.append(dst)
        self.last_saved = saved
        self.saved_txt.insert("end", f"📷 {d}\n" + "".join(f"    {os.path.basename(p)}\n" for p in saved))
        self.saved_txt.see("end")
        self.log(f"📷 存上下實圖 → {d}")
        return saved

    # ------------------------------------------------------------------ 連線
    def _make_links(self):
        from .lecroy import LeCroyScope, SimBus, SimScope
        from .link import Link
        here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
        if self.demo:
            self.bus = SimBus()
        self._snap()
        for m in (MASTER_DEF, SLAVE_DEF):
            addr = self.v[f"addr_{m}"].get()
            if self.demo:
                fac = (lambda m=m, a=addr: SimScope(a, m, bus=self.bus, png=os.path.join(here, f"placeholder_{m}.png")))
            else:
                fac = (lambda m=m, a=addr: LeCroyScope(a, m, log=self.log, timeout_ms=20000))
            self.links[m] = Link(m, fac, log=self.log, on_state=lambda *a: self.q_ui.put(("link",) + a), on_setup=self._bg_setup)
            self.links[m].start()
        from .n6705 import N6705, SimN6705
        addr = self.v["addr_N6705"].get()
        fac = (lambda: SimN6705(addr, bus=self.bus)) if self.demo else (lambda: N6705(addr, log=self.log))
        self.psu = Link("N6705", fac, log=self.log, on_state=lambda *a: self.q_ui.put(("link",) + a),
                        on_setup=self._psu_setup, name="N6705")
        self.psu.start()
        self._host_start()                           # 測試主機（w2agent／u2agent）開程式就自動連線
        if self.v["nvme_on"].get() and self.demo:
            self.after(300, self._nvme_now)
        self.after(1500, self._live_tick)

    def _psu_setup(self, dev, first):
        """N6705 連線 / 重連後：*CLS → 記下有模組的通道 → 對時（u2core.timesync）。不動輸出 / ARB（安全）"""
        from .link import is_link_error
        tag = "" if first else "（重連後）"
        try:
            dev.w("*CLS")
            from . import n6705 as N
            ch = N.installed_channels(dev)
            mods = N.module_models(dev, ch)
            self.q_ui.put(("mods", ch, mods))
            self._bg("N6705", "模組通道" + tag, True, "、".join(f"CH{c} {mods.get(c, '')}".strip() for c in ch))
            from u2core import timesync
            msg = timesync.sync(dev.q, dev.w, dev.idn)
            self._bg("N6705", "對時（中控電腦時間）" + tag, "失敗" not in msg and "未當成成功" not in msg, msg)
        except Exception as e:  # noqa: BLE001
            if is_link_error(e):
                raise
            self._bg("N6705", "對時（中控電腦時間）" + tag, False, f"{type(e).__name__}: {e}")

    def _snap(self):
        """背景執行緒會用到的 UI 值（主執行緒更新）"""
        self.snap = {"master": self.master_model.get(),
                     "names": {m: [(i + 1, NAMES[m][i]) for i in range(NCH[m])] for m in NCH}}

    def _bg(self, m, task, ok, msg=""):
        self.q_ui.put(("bg", m, task, ok, msg))

    def _bg_setup(self, dev, first):
        """連線 / 重連後背景自動：對時 → 主 / 輔同步 → bus name → （重連）上次套用的觸發 /（第一次）Auto scale"""
        from . import busname as BN
        from . import settings as ST
        from .link import is_link_error
        m = dev.model
        role = "master" if m == self.snap.get("master", MASTER_DEF) else "slave"
        tag = "" if first else "（重連後）"

        def step(task, fn):
            try:
                ok, msg = fn()
            except Exception as e:  # noqa: BLE001
                if is_link_error(e):
                    raise
                ok, msg = False, f"{type(e).__name__}: {e}"
            self._bg(m, task + tag, ok, msg)

        def clock():
            if dev.sim:
                return True, "模擬示波器：DATE 略過"
            from u2core.scopeext import set_clock
            msg = set_clock(dev.w, dev.q)
            if "✓" not in msg and "仍差" in msg:              # 示波器 Date/Time 被鎖（SNTP／權限）→ 不當錯誤
                import re as _re
                d = _re.search(r"仍差 ([+-]?[\d.]+) s", msg)
                return True, (f"示波器時鐘鎖住（差 {d.group(1)} s），不改；存檔時間一律用中控電腦" if d else
                              "示波器時鐘鎖住，不改；存檔時間一律用中控電腦")
            return ("✓" in msg), msg

        def sync():
            bad = ST.apply_sync(dev.w, dev.q, role)
            return not bad, "；".join(bad) or ("AUX OUT = TriggerOut" if role == "master" else "EX10 0.5 V ↑")

        def names():
            r = BN.set_names(dev.w, dev.q, self.snap["names"].get(m, []), mode="name", log=None)
            return True, f"{len(r['set'])} CH"

        def pmeas():
            # 12-05 使用者：「實圖波形要開 P 一起抓」→ 一連上就把固定 P 開在兩台（8208HD Mean CH1–CH8；
            # 6104B Mean CH9–CH11、Rise VIN／VBUS、Δt VIN→VBUS）＋統計，📷 存上下實圖、實機畫面、擷取的實圖都有量測列
            from . import pmeas as PM
            slots = PM.parse(PM.fixed_rows(m), m, NCH.get(m, 8))
            bad = PM.setup(dev.w, None if dev.sim else dev.q, slots, PM.inst_max(m), log=None)
            return not bad, "；".join(bad[:3]) or "、".join(s_["label"].split(" ", 1)[1] for s_ in slots)

        step("對時（中控電腦時間）", clock)
        step("主 / 輔觸發同步", sync)
        step("bus name", names)
        step("P 量測（實圖一起顯示）", pmeas)
        cfg = self.last_trig.get(m)
        if cfg is not None:
            step("套用上次的觸發", lambda: (True, "；".join(ST.write_trigger(dev.w, dev.q, cfg["role"], cfg["trig"], cfg["timebase"]))
                                                 if not dev.sim else "模擬"))
        elif first:
            # 12-04 使用者：「請照目前儀器 H/V 設定值去設到 UI 內」→ 開程式連上不再 Auto scale（會蓋掉儀器上調好的 V/div），
            # 改成讀回兩台目前的 V/div／Offset（記住，強制擷取後還原用）＋主機 T/div／Delay → UI
            step("讀回 H/V 設定 → UI", lambda: self._read_hv(m, dev))

    def _on_link(self, m, state, detail):
        role = "ARB 電源" if m == "N6705" else "MASTER 主" if m == self.master_model.get() else "SLAVE 輔"
        lb = self.bg_warn.get(m)
        if state == "up":
            self.st_var[m].set(f"已連線 · {role}")
            self.idn_var[m].set(detail)
            if lb is not None and lb.cget("text").startswith("⚠ USB"):
                lb.pack_forget()
        elif state == "connecting":
            self.st_var[m].set(f"{detail}… · {role}")
        else:
            self.st_var[m].set(f"⚠ 斷線 · {role}")
            if lb is not None:
                lb.configure(text=f"⚠ USB 中斷 — 背景重連中（{detail[:60]}）")
                lb.pack(side="left", padx=(8, 0))
        try:
            self.rows[m].dot.set("#999999" if state != "up" else PASS_C[0])
        except Exception:  # noqa: BLE001
            pass
        if m != "N6705" and not (self.cap and self.cap.running):
            self._sync_pill()
            ups = [k for k, ln in self.links.items() if ln.up]
            self.v_status.set("兩台已連線，待命" if len(ups) == 2 else
                              "、".join(f"{k} {'已連線' if self.links[k].up else '斷線 / 連線中'}" for k in self.links))

    def _sync_pill(self):
        """右上「主 / 輔觸發」：兩台都連上才是已同步；否則寫哪一台沒連上"""
        down = [m for m, ln in self.links.items() if not ln.up]
        try:
            if not down:
                self.lb_v.configure(text="已同步", fg=PASS_C[0], bg=PASS_C[1])
            else:
                self.lb_v.configure(text=("未連線" if len(down) == 2 else f"{down[0][:4]} 未連"), fg=ERR_C[0], bg=ERR_C[1])
        except tk.TclError:
            pass

    def sim_unplug(self, m, sec):
        if self.bus is not None:
            self.bus.unplug(m, sec)
            self.log(f"示範：模擬拔掉 {m} 的 USB {sec:g} s")

    # ------------------------------------------------------------------ UI 佇列
    def _pump(self):
        try:
            while True:
                it = self.q_ui.get_nowait()
                k = it[0]
                if k == "log_line":
                    self._log_line(it[1])
                elif k == "link":
                    self._on_link(*it[1:])
                elif k == "bg":
                    self.bg_result(*it[1:])
                elif k == "cap":
                    self._on_cap(it[1], it[2])
                elif k == "shots":
                    for m, p in it[1].items():
                        self.shots[m]["src"] = p
                    self._fit_shots()
                elif k == "psu_out":
                    on = it[1]
                    self._psu_state = "run" if on else "idle"
                    self.v_psu_bar.set("N6705 輸出：" + ("ON " + "、".join(self._ch_name(c) for c in on) if on else "全部 OFF"))
                elif k == "hostos":
                    self._host_os_show(it[1])
                elif k == "mods":
                    self._set_mods(it[1], it[2])
                elif k == "ps":
                    self.v_ps_read.set(it[1])
                elif k == "html":
                    self._on_html(it[1], it[2])
                elif k == "status":
                    self.v_status.set(it[1])
                elif k == "call":
                    it[1]()
                elif k == "nvme":
                    rows, note = it[1], it[2]
                    self.log(f"測試主機 NVMe rescan：{note}")
                    self._nvme_fill(rows)
        except queue.Empty:
            pass
        self.after(100, self._pump)

    # ------------------------------------------------------------------ 擷取
    def _capture_cfg(self, count=None):
        self._snap()
        try:
            n = int(float(self.v["cap_n"].get())) if count is None else int(count)
        except ValueError:
            n = 1
        try:
            to = float(self.v["cap_to"].get() or 0)
        except ValueError:
            to = 0.0
        base = self.v["folder"].get().strip()
        if not base or not os.path.isdir(os.path.dirname(base.rstrip("\\/")) or "."):
            base = os.path.join(os.path.expanduser("~"), "Desktop", "scope waveform")
        try:
            tlv = float(self.v["trig_level"].get())
        except ValueError:
            tlv = self._trig_vnom(TRIG_NAME) * 0.5
        trig = {"src": self.v["trig_src"].get().split()[0], "level": tlv, "slope": self.v["trig_slope"].get()}
        force = bool(self.v["arb_force"].get())
        return dict(count=n, trig_timeout_s=to, base=base, prefix=self.v["prefix"].get().strip(),
                    chans={m: [(i + 1, NAMES[m][i]) for i in range(NCH[m])] for m in NCH},
                    fmt={"png": True, "trc": self.v["fmt_trc"].get(), "csv": self.v["fmt_csv"].get(), "npz": self.v["fmt_npz"].get()},
                    legend=self._legend(), trig=trig, trig_text=self._trig_text(), nvme=self._nvme_cfg(),
                    force_on_miss=force, autoscale_on_miss=force, autoscale=self._autoscale_plan(),
                    vhold={k: [dict(r) for r in v] for k, v in getattr(self, "scope_vhold", {}).items()}, ref=self.v["ref"].get() or "VIN",
                    timebase_text=f"{self.v['tdiv'].get()} s/div、Delay {self.v['delay'].get()} s", html=True,
                    units={m: {i + 1: "A" for i in range(NCH[m]) if NAMES[m][i] in UNIT_A} for m in NCH})

    def _autoscale_plan(self):
        """強制擷取後 Auto scale：電壓通道用標稱；VIN／VBUS 用這組 ARB 的最高電壓"""
        vtop = self._arb_vtop()
        plan = {}
        for m in NCH:
            rows = []
            for i, nm in enumerate(NAMES[m]):
                if nm in UNIT_A:
                    continue
                vn = VNOM.get(nm, 0)
                if nm in ("VIN", "VBUS") and vtop > 0:
                    vn = vtop                       # 12-04：PJ2 M.2 VIN 3.3 V 不要被 12 V 標稱撐成 5 V/div
                if vn:
                    rows.append({"ch": i + 1, "vmax": float(vn)})
            plan[m] = rows
        return plan

    def start_arb_capture(self, loops=None):
        """⚡ ARB＋擷取：兩台 arm → N6705 下載 / 啟動 ARB → 等觸發 → 讀 / 存（循環 N 次 × case）"""
        self._sync_trig_from_tpl()
        try:
            arb = self._arb_cfg()
        except ValueError as e:
            self.v_arb_msg.set(f"✗ {e}")
            self.v_status.set(f"✗ ARB 設定有誤：{e}")
            self.log(f"✗ ARB 設定有誤：{e}")
            return
        if not (self.psu and self.psu.up):
            self.v_arb_msg.set("✗ N6705 還沒連線（背景重連中）")
            self.v_status.set("✗ N6705 還沒連線（背景重連中）")
            return
        try:
            n = int(float(self.v["arb_loops"].get())) if loops is None else int(loops)
        except ValueError:
            n = 1
        self.start_capture(count=0 if n <= 0 else n * arb["nsweep"], arb=arb)

    def start_capture(self, count=None, arb=None):
        from .capture import Capture
        if self.cap is not None and self.cap.running:
            return
        if self._os_switching():
            self.v_status.set("✗ 測試主機正在切換 OS／重開，等它回來再開始")
            return
        self._read_back_now()
        self.autosave()
        cfg = self._capture_cfg(count)
        if arb:
            cfg["arb"] = arb
        m = self.master_model.get()
        s = SLAVE_DEF if m == MASTER_DEF else MASTER_DEF
        self.cap = Capture({"master": self.links[m], "slave": self.links[s]}, cfg, log=self.log,
                           emit=lambda k, d: self.q_ui.put(("cap", k, d)), psu=self.psu if arb else None)
        n = cfg["count"]
        self.pb.configure(mode="determinate" if n > 0 else "indeterminate", maximum=max(n, 1), value=0)
        if n <= 0:
            self.pb.start(80)
        for b in (self.btn_go, self.btn_arb):
            b.configure(state="disabled")
        self.btn_stop.configure(state="normal")
        self._cap_last = "—"
        self._run_tpl = (cfg.get("arb") or {}).get("chans", [{}])[0].get("tpl") if cfg.get("arb") else None
        self._run_case, self._run_t0, self._run_t00, self._prog_d = None, None, time.monotonic(), None
        if self._run_tpl:
            self._case_stat[self._run_tpl] = {}
            self._case_fill()
        self._head_text()
        self._rail_fill([])
        self.v_rail_note.set("電壓 V、時間 ms；擷取中…")
        self.cap.start()
        self._prog_tick()                 # 要在 cap.start() 之後：之前 running 還是 False，計時器一開始就停掉（12-04 實機）

    def stop_capture(self):
        if self.cap is not None:
            self.cap.stop()
            self.log("■ 停止（等這一次結束）")

    def _prog_text(self, n, N, state="", msg="", d=None):
        cnt = f"{n} / {N}" if N > 0 else f"{n} 次（直到停止）"
        st = self.STATE_TXT.get(state, state)
        d = d or {}
        cur = ""
        if d.get("seq"):                                   # 12-04：正在跑第幾個、哪個 case、這個 case 花了多久、全部花了多久
            cur = (f"　·　跑第 {d['seq']}{'' if N <= 0 else f' / {N}'} 個" + (f"（{d['case_txt']}）" if d.get("case_txt") else "")
                   + f" 已 {self._mmss(getattr(self, '_run_t0', None))}")
        tot = f"　·　總計 {self._mmss(getattr(self, '_run_t00', None))}" if getattr(self, "_run_t00", None) else ""
        return f"{cnt}{cur}　·　{st}" + (f"：{msg}" if msg and msg != st else "") + tot + f"　·　最後觸發 {self._cap_last}"

    @staticmethod
    def _mmss(t0):
        if t0 is None:
            return "0:00"
        sec = int(time.monotonic() - t0)
        return f"{sec // 3600}:{sec // 60 % 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60}:{sec % 60:02d}"

    def _case_mark(self, idx, txt, tag):
        """case 表「進度」欄（擷取中）；切到別的 Test ID 也記著，切回來還看得到"""
        tpl = getattr(self, "_run_tpl", None)
        if idx is None or not tpl:
            return
        self._case_stat.setdefault(tpl, {})[idx] = (txt, tag)
        tv = getattr(self, "tv_case", None)
        if tv is None or self.v["arb_tpl"].get() != tpl or not tv.exists(str(idx)):
            return
        tv.set(str(idx), "stat", txt)
        tags = tuple(t for t in tv.item(str(idx), "tags") if not t.startswith("st_")) + (tag,)
        tv.item(str(idx), tags=tags)
        if tag == "st_run":
            tv.see(str(idx))

    def _prog_tick(self):
        """擷取中每秒更新一次已花時間（等認碟／重開主機時畫面也會動）"""
        if self.cap is None or not self.cap.running:
            return
        d = getattr(self, "_prog_d", None)
        if d:
            N = self.cap.cfg["count"]
            st = d.get("state", "")
            self.v_prog.set(self._prog_text(d.get("n", 0), N, st, d.get("msg", ""), d))
            if self._run_t0 is not None:
                self._case_mark(self._run_case, f"▶ {self.STATE_SHORT.get(st, st)} {self._mmss(self._run_t0)}", "st_run")
        try:
            self.after(1000, self._prog_tick)
        except tk.TclError:
            pass

    def _set_trig(self, st, txt):
        self._trig_state = st
        self.v_trig_bar.set(f"觸發：{txt}")

    def _psu_out_tick(self):
        """每 0.5 s 問一次 N6705 有模組通道的 OUTP? → 「N6705 輸出」燈條"""
        try:
            psu = self.psu
            if psu is None or not psu.up:
                self._psu_state = "—"
                self.v_psu_bar.set("N6705：未連線")
            elif not getattr(self, "_psu_busy", False):
                self._psu_busy = True

                def job():
                    try:
                        from . import n6705 as N
                        st = psu.call(lambda d: N.output_states(d))
                        self.q_ui.put(("psu_out", [ch for ch, v in sorted(st.items()) if v]))
                    except Exception:  # noqa: BLE001
                        pass
                    finally:
                        self._psu_busy = False
                threading.Thread(target=job, daemon=True).start()
        finally:
            try:
                self.after(500, self._psu_out_tick)
            except tk.TclError:
                pass

    def _on_cap(self, kind, d):
        N = self.cap.cfg["count"] if self.cap else 0
        if kind == "progress":
            st = d.get("state", "")
            self._set_trig("run" if st in self.TRIG_RUN_STATES else "ABORTED" if st == "paused" else "idle",
                           {"waiting": "等觸發", "arb": "ARB 跑中，等觸發", "paused": "暫停（斷線）", "reading": "讀波形／存檔",
                            "arming": "arm 中", "nvme": "等認盤"}.get(st, "擷取中"))
            if d.get("case_idx") is not None and d.get("case_idx") != self._run_case:
                self._run_case, self._run_t0 = d["case_idx"], time.monotonic()
            self._prog_d = d
            txt = self._prog_text(d.get("n", 0), N, st, d.get("msg", ""), d)
            self.v_prog.set(txt)
            self._case_mark(self._run_case, f"▶ {self.STATE_SHORT.get(st, st)} {self._mmss(self._run_t0)}", "st_run")
            self.v_status.set(f"擷取 {txt}")
            bad = st == "paused"
            self.lb_v.configure(text="暫停" if bad else "擷取中", fg=(ERR_C if bad else PASS_C)[0], bg=(ERR_C if bad else PASS_C)[1])
        elif kind == "captured":
            if N > 0:
                self.pb.configure(value=d["seq"])
            nv = d.get("nvme")
            nvr = (nv or {}).get("result") if isinstance(nv, dict) else None
            if d.get("missed"):
                self._case_mark(self._run_case, f"✗ 未觸發 {self._mmss(self._run_t0)}", "st_fail")
            else:
                ok = nvr in (None, "", "OK")
                lk = (nv or {}).get("link", "") if isinstance(nv, dict) else ""
                self._case_mark(self._run_case, f"{'✓ PASS' if ok else '✗ ' + str(nvr)} {lk} {self._mmss(self._run_t0)}".replace("  ", " "),
                                "st_pass" if ok else "st_fail")
            self._run_t0 = None
            if d.get("missed"):
                self.v_prog.set(self._prog_text(d["seq"], N, "未觸發"))
                self.saved_txt.insert("end", f"#{d['seq']}  未觸發（{d.get('arb', '')}）：{d.get('msg', '')}\n")
            else:
                self._cap_last = d["time"]
                self.v_prog.set(self._prog_text(d["seq"], N, "已存"))
                for m, p in d["pngs"].items():
                    self.shots[m]["src"] = p
                self._fit_shots()
                if d.get("design_png"):
                    self._design_src = d["design_png"]
                    if self.v_view.get() == "設計":
                        self._fit_design()
                try:
                    self._wave_show(d)
                except Exception as e:  # noqa: BLE001
                    self.log(f"⚠ 波形檢視：{type(e).__name__}: {e}")
                if d.get("rail_rows") is not None and self.cap is not None:
                    rs = self.cap.rail_stats
                    self._rail_fill(d["rail_rows"], rs.n_up, rs.n_dn)
                self.saved_txt.insert("end", f"#{d['seq']}  {d['time']}" + ("　（未觸發 → 強制擷取）" if d.get("forced") else "")
                                      + f"　{os.path.basename(d['folder'])}　{len(d['files'])} 個檔\n")
                self.last_saved = d["files"]
            if nv is not None:
                self.saved_txt.insert("end", f"    NVMe：{self._nvme_res_text(nv)}\n")
                self._nvme_fill(nv)
            self.saved_txt.see("end")
        elif kind == "vdiv":
            if d.get("rows"):                            # 12-04：Auto scale 調完讀回 → 記成最後的 V/div 並存檔
                if not hasattr(self, "scope_vhold"):
                    self.scope_vhold = {}
                self.scope_vhold[d["model"]] = [dict(r) for r in d["rows"] if r.get("vdiv")]
                self._vhold_time = time.strftime("%Y-%m-%d %H:%M:%S")
                self.autosave()
            self.log(f"[{d['model']}] 強制擷取後 Auto scale 讀回：" + "、".join(
                f"C{r['ch']} {r['vdiv']:g}/div" for r in d.get("rows") or [] if r.get("vdiv") is not None))
        elif kind == "nvme_drop":
            self._drop_seq = "開始前" if d.get("pre") else d["seq"]
            if d.get("pre"):
                self.v_status.set("■ 開始前認不到 NVMe → 沒有開始（N6705 沒下載 ARB、輸出不動）")
            else:
                self.v_status.set(f"■ 掉盤，已停止擷取（第 {d['seq']} 次）— 波形已保留；N6705 輸出未關")
            self._nvme_fill(d["nvme"])
        elif kind == "nvme_pre":
            self._nvme_fill(d["nvme"])
        elif kind in ("finished", "error"):
            self._set_trig("ERROR" if kind == "error" else "idle", "錯誤停止" if kind == "error" else "待命")
            if str(self.pb.cget("mode")) == "indeterminate":       # determinate 的 stop() 會把進度歸零 → 只停跑馬燈
                self.pb.stop()
                self.pb.configure(mode="determinate", value=0)
            for b in (self.btn_go, self.btn_arb):
                b.configure(state="normal")
            self.btn_stop.configure(state="disabled")
            self._sync_pill()
            if d.get("dir") or (self.cap and self.cap.run_dir):
                self._last_run = d.get("dir") or self.cap.run_dir
                self.btn_html.configure(state="normal")
            if self._run_t0 is not None:                       # 跑到一半停止 / 出錯
                self._case_mark(self._run_case, f"■ 中止 {self._mmss(self._run_t0)}", "st_fail")
                self._run_t0 = None
            if kind == "finished":
                gaps = d.get("gaps") or []
                self.v_prog.set(self._prog_text(d["n"], N, "完成") + (f"（斷線空檔 {len(gaps)} 次）" if gaps else ""))
                if getattr(self, "_drop_seq", None) == "開始前":
                    self.v_status.set(f"■ 開始前認不到 NVMe → 沒有開始（N6705 沒下載 ARB、輸出不動）→ {d['dir']}")
                    self._drop_seq = None
                elif getattr(self, "_drop_seq", None):
                    self.v_status.set(f"■ 掉盤停止：第 {self._drop_seq} 次掉盤，共完成 {d['n']} 次 → {d['dir']}")
                    self._drop_seq = None
                else:
                    self.v_status.set(f"擷取完成 {d['n']}{'' if N <= 0 else f' / {N}'} 次 → {d['dir']}")
                self.saved_txt.insert("end", f"■ 完成 {d['n']} 次 → {d['dir']}\n")
                if d.get("report"):
                    self.saved_txt.insert("end", f"📄 HTML 報告 → {d['report']}\n")
                self.saved_txt.see("end")
            else:
                self.v_status.set(f"✗ 擷取停止：{d.get('msg', '')}")

    def export_html(self, open_it=True):
        """📄 匯出 HTML：重產最近一次 run 的 報告.html（背景執行，圖多時要幾秒）→ 用瀏覽器打開"""
        d = self._last_run
        if not d or not os.path.isdir(d):
            self.v_status.set("還沒有擷取過，沒有報告可以匯出")
            return
        self.btn_html.configure(state="disabled")
        self.v_status.set("產生 HTML 報告中…")

        def job():
            try:
                from . import report as RP
                p = RP.build(d, log=self.log)
                self.q_ui.put(("html", p, None))
            except Exception as e:  # noqa: BLE001
                self.q_ui.put(("html", "", f"{type(e).__name__}: {e}"))
        self._html_open = open_it
        threading.Thread(target=job, daemon=True).start()

    def _on_html(self, path, err):
        self.btn_html.configure(state="normal")
        if err:
            self.v_status.set(f"✗ HTML 報告失敗：{err}")
            return
        self.v_status.set(f"📄 HTML 報告 → {path}")
        self.saved_txt.insert("end", f"📄 HTML 報告 → {path}\n")
        self.saved_txt.see("end")
        if getattr(self, "_html_open", True):
            try:
                import webbrowser
                webbrowser.open("file:///" + path.replace("\\", "/").lstrip("/"))
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------------ 實圖即時更新 ＋ 連線心跳
    def _live_tick(self):
        busy = self.cap is not None and self.cap.running
        every = {"0.5 s": 0.5, "1 s": 1.0, "2 s": 2.0, "5 s": 5.0}.get(self.v["shot_every"].get())
        if not busy and not getattr(self, "_live_busy", False):
            ups = [m for m, ln in self.links.items() if ln.up]
            live = bool(self.v["live"].get() and every and ups)
            self._live_busy = True

            def job():
                import tempfile
                out = {}
                try:
                    for m in ups:
                        ln = self.links[m]
                        if live:
                            png = ln.call(lambda d: d.screen_png())
                            p = os.path.join(tempfile.gettempdir(), f"scope_wave_saver_live_{m}.png")
                            with open(p, "wb") as f:
                                f.write(png)
                            out[m] = p
                        else:
                            ln.q("*OPC?")                        # 心跳：閒置時也能發現 USB 被拔
                except Exception:  # noqa: BLE001
                    pass
                finally:
                    self._live_busy = False
                if out:
                    self.q_ui.put(("shots", out))
            threading.Thread(target=job, daemon=True).start()
        self.after(int(1000 * (every or 3.0)), self._live_tick)

    def _quit(self):
        self.autosave()
        if getattr(self, "_wu_win", None) is not None:      # Windows 更新轉送開著 → 先停（w2agent 還原測試主機 proxy）
            try:
                self._wu_close()
            except Exception:  # noqa: BLE001
                pass
        if self.cap is not None:
            self.cap.stop()
            if self.cap.running and self.cap.cfg.get("arb"):
                self.cap.th.join(3.0)                 # 等 N6705 安全中止送完
        # 2026-12-04 本機：6104B 背景重連卡在 VISA（USB 找不到／別的 VISA 工具在掃描），按 ✕ 關程式整個畫面卡死，
        # 只能工作管理員結束 → 關儀器、放開測試主機改在背景做，最多等 QUIT_WAIT_S 秒，卡住也照樣關視窗、結束程式
        links = list(self.links.values()) + ([self.psu] if self.psu else [])
        pcl = self.pclink

        def close_all():
            for ln in links:
                try:
                    ln.close()
                except Exception:  # noqa: BLE001
                    pass
            try:                                      # 放開測試主機的 COM／網路連線（下次開程式再自動連）
                if pcl is not None:
                    pcl.close_all()
            except Exception:  # noqa: BLE001
                pass
        th = threading.Thread(target=close_all, daemon=True)
        th.start()
        th.join(QUIT_WAIT_S)
        self._quit_hung = th.is_alive()
        if self._quit_hung:
            self._log_line(f"{_dt.datetime.now():%H:%M:%S}  關程式：儀器關閉 {QUIT_WAIT_S:g} s 內沒結束（VISA 卡住）→ 直接結束程式")
        try:
            self._persist_sash()
            self.ui_store.save()
        except Exception:  # noqa: BLE001
            pass
        self.destroy()


QUIT_WAIT_S = 4.0          # 關程式時等儀器關閉最多幾秒（VISA 卡住也不讓視窗卡死）


def set_sim_window(t0_ms, t1_ms):
    """示範：模擬波形時間窗（ms）。預設 -2,8 只看得到 RSTn 前後；-8,10 上電、下電整段都在畫面內"""
    from . import lecroy as _lc
    d = list(_lc.sim_waves.__defaults__)     # (jit, t0, t1, n, rng, direction, vnom)
    d[1], d[2] = t0_ms * 1e-3, t1_ms * 1e-3
    _lc.sim_waves.__defaults__ = tuple(d)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true", help="示範模式（模擬示波器 ＋ 模擬 N6705，不碰實機）")
    ap.add_argument("--real", action="store_true", help="（舊參數，現在預設就是接實機）")
    ap.add_argument("--shot", default="", help="截圖存檔路徑（給 review 用）")
    ap.add_argument("--shot-after", type=float, default=2.5, help="幾秒後截圖")
    ap.add_argument("--layout", default="", help="版面 json（收合／分隔條）；「-」= 不讀不寫")
    ap.add_argument("--settings", default=None, help="設定檔（自動儲存）；「-」= 不讀不寫")
    ap.add_argument("--fold", default="", help="（測試／截圖）強制收合的子視窗 key，逗號分隔")
    ap.add_argument("--unfold", default="", help="（測試／截圖）強制展開的子視窗 key，逗號分隔")
    ap.add_argument("--capture", type=int, default=None, help="（測試）啟動後自動開始擷取 N 次（0 = 直到停止）")
    ap.add_argument("--arb", type=int, default=None, help="（測試）啟動後自動 ⚡ ARB＋擷取，循環 N 次")
    ap.add_argument("--arb-tpl", default="", help="（測試）SV3 / SV5 / SV10 / SV11 / SV12 / CUSTOM")
    ap.add_argument("--arb-ch", type=int, default=None, help="（測試）ARB 輸出通道 1/2/3/4（預設 3）")
    ap.add_argument("--unplug", default="", help="（示範測試）MODEL:秒數@幾秒後，例如 6104B:4@3")
    ap.add_argument("--folder", default="", help="存檔資料夾")
    ap.add_argument("--nvme", action="store_true", help="（測試／截圖）啟用自動認碟")
    ap.add_argument("--nvme-fail-rate", type=float, default=0.0, help="（示範）自動 rescan 出狀況的機率 0–1")
    ap.add_argument("--nvme-sim-seq", default="", help="（示範）自動 rescan 情境依序循環：ok,drop,late,down_speed,down_width,smart")
    ap.add_argument("--sim-window", default="", help="（示範／截圖）模擬波形的時間窗 T0,T1（ms，例如 -8,10）；預設 -2,8")
    a = ap.parse_args(argv)
    if a.sim_window:
        set_sim_window(*(float(x) for x in a.sim_window.split(",")))
    shot_mode = bool(a.shot)
    layout = a.layout or ("-" if shot_mode else "")
    settings = a.settings if a.settings is not None else ("-" if shot_mode else None)
    from . import screenfit as _SF
    _SF.dpi_aware()
    app = WaveSaverUI(demo=bool(a.demo) and not a.real, layout=layout, settings=settings)
    if a.folder:
        app.v["folder"].set(a.folder)
    if a.arb_ch is not None:
        app._pick_ch(int(a.arb_ch))
    if a.arb_tpl:
        app._pick_tpl(a.arb_tpl.strip().upper())
    app._nvme_fail_rate, app._nvme_sim_seq = a.nvme_fail_rate, a.nvme_sim_seq
    if a.nvme or a.nvme_fail_rate or a.nvme_sim_seq:
        def _en():
            app.v["nvme_on"].set(True)
            app._nvme_toggle()
        app.after(200, _en)
    if a.fold or a.unfold:
        app.after(250, lambda: app._apply_fold(a.fold, a.unfold))
    if a.arb is not None:
        app.after(1800, lambda: app.start_arb_capture(loops=a.arb))
    if a.capture is not None:
        app.after(1500, lambda: app.start_capture(count=a.capture))
    if a.unplug:
        mdl, rest = a.unplug.split(":")
        sec, at = rest.split("@")
        app.after(int(float(at) * 1000), lambda: app.sim_unplug(mdl, float(sec)))
    if a.shot:
        def shot():
            app.update_idletasks()
            from PIL import ImageGrab
            ImageGrab.grab(bbox=(0, 0, app.winfo_width(), app.winfo_height()), xdisplay=os.environ.get("DISPLAY")).save(a.shot)
            app._quit()
        app.after(int(a.shot_after * 1000), shot)
    app.mainloop()
    if getattr(app, "_quit_hung", False):              # 儀器關閉卡住的背景執行緒會讓 Python 不結束 → 直接結束行程
        os._exit(0)


if __name__ == "__main__":
    main()
