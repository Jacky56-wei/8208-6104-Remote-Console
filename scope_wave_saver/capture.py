# -*- coding: utf-8 -*-
"""連續擷取（觸發次數 N 或一直到 ■ 停止）：每次觸發自動存一組，帶序號，外加跨次數的 summary.csv。

每一次（照 u2core/scope8208 arm_single / wait_acq、u2core/scope2 wait_b 的順序）：
  1. 兩台都要已連線（斷線 → 暫停，等重連；空檔寫紀錄 ＋ summary 備註）
  2. 輔 SLAVE 先 arm：STOP → INR?（清除）→ TRIG_MODE SINGLE → 讀回 TRIG_MODE? = SINGLE
  3. 主 MASTER 再 arm（同上）→ 等 pre-trigger 填滿（5·T/div + TRIG_DELAY，+ max(0.2 s, 5 %)）→「等觸發」
  4. 等主觸發：每 15 ms INR? bit0（每第 10 次改問 TRIG_MODE? = STOP）
  5. 主觸發後等輔（≤ SLAVE_WAIT_S）→ 兩台 WaitUntilIdle → 才讀
  6. 讀：兩台 SCREEN_DUMP、開啟通道 Cn:WAVEFORM? ALL
  7. 存：<序號>_畫面_上下.png（上下無縫）、兩台原始實圖、.trc / CSV / NPZ、info.json、
     <序號>_波形.png（各通道，PC 畫）、<序號>_ARB波形.png（這個 ARB case；報告用）
     （2026-12-02 使用者：「控制 ARB 加兩台示波器波形抓取」「多一個自動認碟功能」→ 拿掉 P 量測、時序、突波雜訊、規格判比）
  ARB（N6705，cfg["arb"]）：兩台 arm 完 → 下載各通道 ARB（每次擷取用掃描的下一個值）→ OUTP ON → INIT:TRAN → *TRG
     → 等主觸發（逾時 = ARB 長度 + 1 s；沒觸發 = DUT 沒掉電 / 觸發條件沒成立）
       ● 2026-11-29 使用者：「沒觸發也可存波形 + auto scale」→ cfg["force_on_miss"]（預設開）：主送 FRTR 強制擷取
         （輔沒跟就也送 FRTR），一樣存波形、summary「觸發方式」= 未觸發 → 強制擷取；
         存完兩台依 cfg["autoscale"] 做 Auto scale（VIN 範圍 = 這組 ARB 最高電壓），調完讀回 V/div → emit("vdiv")（寫紀錄）。
         關掉 → 舊行為：summary 記「未觸發」、不存波形
     Test ID（SV3／5／10／11／12）：每個 case 一列寫到 TestID_結果.csv（Case | 條件 | Point | 觸發 | PC recognition | Notes）
     停止 / 錯誤 → N6705 安全中止（ABOR:TRAN → OUTP OFF，或維持最後電壓）
  7a. 各 rail Rise／Fall time、Δt（對 VIN）＋ 跨次數平均 → rail_時序整理.csv（railstat.py；12-02 使用者要的整理表）
  7b. 上電後自動 NVMe rescan（選用，nvmecheck.py 背景執行）→ 判定寫入 summary.csv、info.json、nvme_check.log
  8. summary.csv 加一列（序號、時間、上電 / 下電、觸發方式、輔有沒有觸發、ARB、NVMe 認碟判定）
  9. 全部結束 → 報告.html（report.py：測試資訊、儀器型號、中控電腦、結果總覽、Test ID 結果、Rail 時序整理、每次上下實圖）
資料夾：<存到>\\<前綴>_<日期時間>_連續\\0001_210012\\0001_畫面_上下.png …、summary.csv 在 _連續 資料夾。
"""
from __future__ import annotations

import csv
import datetime as _dt
import json
import os
import threading
import time

import numpy as np

from . import composite as CP
from . import nvmecheck as NV
from . import nvmehost as NH
from . import sequencing as SQ
from .lecroy import parse_wavedesc
from .link import Disconnected

POLL_S = 0.015
FORCE_WAIT_S = 3.0
TID_HEAD = ["序號", "Test ID", "Case", "條件", "Point", "觸發", "PC recognition", "Notes", "資料夾"]
ARM_CONFIRM_S = 5.0
SLAVE_WAIT_S = 3.0
INR_NEW_SIGNAL = 0x0001


def _num(s):
    import re
    m = re.search(r"[-+]?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?", str(s))
    return float(m.group()) if m else None



LOW_FRAC = 0.1          # ARB 準位 ≤ 最高電壓 10 % 算「0 V／DUT 沒電」
OFF_S_DEF = 1.0         # ramp up 前先下電：降到 0 V 後至少停這麼久（DUT 完全斷電）


def _arb_levels(cfg):
    """ARB 的 (開始電壓, 結束後電壓, 最高電壓)；結束後 = Last Arb Value 停在最後點，否則回 DC 值"""
    try:
        from u2core import arbmodule as AM
        pts = AM.expand(cfg, tail=False, cycles=1)["points"]
    except Exception:  # noqa: BLE001
        pts = []
    if not pts:
        return 0.0, 0.0, 0.0
    vs = [float(v) for _t, v in pts]
    end = vs[-1] if getattr(cfg, "last_value", False) else float(getattr(cfg, "dc_value", vs[-1]) or 0.0)
    return vs[0], end, max(max(vs), end)

class TriggerTimeout(RuntimeError):
    pass


class Stopped(RuntimeError):
    pass


def arm_single(link, stop_evt=None):
    """STOP → INR?（清除）→ TRIG_MODE SINGLE → 讀回 TRIG_MODE? = SINGLE → True / None（未確認）"""
    link.w("STOP")
    try:
        link.q("INR?")
    except Disconnected:
        raise
    except Exception:  # noqa: BLE001
        pass
    link.w("TRIG_MODE SINGLE")
    t_end = time.time() + ARM_CONFIRM_S
    while time.time() < t_end:
        if stop_evt is not None and stop_evt.is_set():
            raise Stopped()
        if "SING" in str(link.q("TRIG_MODE?")).upper():
            return True
        time.sleep(0.01)
    return None


def pretrig_s(link):
    try:
        td = _num(link.q("TIME_DIV?")) or 0.0
        dl = _num(link.q("TRIG_DELAY?")) or 0.0
    except Disconnected:
        raise
    except Exception:  # noqa: BLE001
        return 0.0
    # 12-04 實機：輔 50 ms/div、Delay 0.719 s（觸發點在畫面右邊外面）→ 觸發前要先收滿 0.969 s；
    # 以前上限卡在 10 格（0.5 s），ARB 太早啟動 → 輔 7 次只觸發 3 次。改成照實際的觸發前長度（最多 30 s）
    return min(max(5.0 * td + dl, 0.0), 30.0) if td > 0 else 0.0


def wait_trig(link, timeout_s, stop_evt=None):
    """True = 已觸發；False = 逾時（timeout_s ≤ 0 → 一直等到停止）"""
    t0, k = time.time(), 0
    while timeout_s <= 0 or time.time() - t0 < timeout_s:
        if stop_evt is not None and stop_evt.is_set():
            raise Stopped()
        if k % 10 == 9:
            hit = "STOP" in str(link.q("TRIG_MODE?")).upper()
        else:
            hit = bool(int(_num(link.q("INR?")) or 0) & INR_NEW_SIGNAL)
        if hit:
            return True
        k += 1
        time.sleep(POLL_S)
    return False


def wait_idle(link, to=10.0):
    try:
        r = str(link.q(f"VBS? 'return=app.WaitUntilIdle({to:g})'")).strip()
        return r.upper().replace("VBS", "").strip() not in ("0", "FALSE", "")
    except Disconnected:
        raise
    except Exception:  # noqa: BLE001
        try:
            return str(link.q("*OPC?")).strip().startswith("1")
        except Disconnected:
            raise
        except Exception:  # noqa: BLE001
            return None


class Capture:
    """背景執行緒跑連續擷取；emit(kind, dict) 給 UI（UI 用 queue 收，Tk 只在主執行緒更新）"""

    def __init__(self, links, cfg, log=print, emit=None, psu=None):
        self.links = links                     # {"master": Link, "slave": Link}
        self.psu = psu                         # N6705 Link（cfg["arb"] 有設才用）
        self.cfg = cfg                         # UI 開始時的設定快照（見 gui._capture_cfg）
        self.log = log
        self.emit = emit or (lambda *_: None)
        self.stop_evt = threading.Event()
        self.th = None
        self.run_dir = None
        self.done = 0
        self.gaps = []
        self._gap_note = ""
        self._sum_cols = None
        self._arb_txt, self._arb_info = "", None
        self._pending = []
        self._nv = None                        # nvmecheck.AutoRescan（上電後自動 rescan 認盤，選用）
        self._nvme_last = None
        self._hold_output = False              # 掉盤停止：N6705 只停 ARB、不關輸出
        self.gate_fails = []                   # 認碟關卡逾時、選「繼續下一個 case」的序號
        self._arb_end = {}                     # 各 ARB 通道上一個 case 結束時的電壓（None = 不知道，例如手動開著）
        self._arb_off = False                  # 這次 ARB 結束在 0 V（下電 case）→ DUT 沒電，不認碟
        self._trig_how = "主觸發"
        self._tid_rows = []
        self._pm_slots = {}                    # 12-05 固定 P 量測：{model: slots}
        self._pm_rows = []                     # P量測整理.csv 的列
        from .railstat import RailStats
        self.rail_stats = RailStats(ref=cfg.get("ref", "VIN"))   # 各 rail Rise／Fall／Δt 跨次數平均

    # ---------------------------------------------------------------- 控制
    def start(self):
        self.th = threading.Thread(target=self._run, name="capture", daemon=True)
        self.th.start()

    def stop(self):
        self.stop_evt.set()

    @property
    def running(self):
        return self.th is not None and self.th.is_alive()

    # ---------------------------------------------------------------- 主迴圈
    def _run(self):
        c = self.cfg
        n_tot = int(c.get("count") or 0)
        stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        self.run_dir = os.path.join(c["base"], "_".join(x for x in (c.get("prefix", ""), stamp) if x)
                                    + ("_連續" if n_tot != 1 else ""))
        os.makedirs(self.run_dir, exist_ok=True)
        try:                                                      # 報告用：儀器型號、中控電腦、ARB、觸發
            from . import report as RP
            with open(os.path.join(self.run_dir, "run_info.json"), "w", encoding="utf-8") as f:
                json.dump(RP.run_info(self), f, ensure_ascii=False, indent=1)
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ run_info.json 寫入失敗：{type(e).__name__}: {e}")
        self._nv = NV.AutoRescan(c.get("nvme"), run_dir_fn=lambda: self.run_dir, log=self.log, stop_evt=self.stop_evt)
        if self._nv.enabled:
            n = self._nv.n
            self.log(f"測試主機自動 rescan 認盤：開（上電後等 {n['settle_s']:g} s、逾時 {n['timeout_s']:g} s、重試 {n['retries']} 次"
                     + (f"、預期 {n['expect']}" if n.get('expect') else "、link 以第一次 OK 為基準")
                     + ("、掉盤時停止擷取" if n.get('stop_on_drop') else "") + "）")
        self.log(f"▶ 開始擷取：{'一直到 ■ 停止' if n_tot <= 0 else f'{n_tot} 次'} → {self.run_dir}")
        seq = 1
        try:
            self._pm_setup()
            self._nvme_precheck(n_tot)
            while not self.stop_evt.is_set() and (n_tot <= 0 or seq <= n_tot):
                self._wait_links(seq, n_tot)
                if self.stop_evt.is_set():
                    break
                try:
                    res = self.once(seq, n_tot)
                except Disconnected as e:
                    self.log(f"⚠ 第 {seq} 次擷取中斷線（{e}）→ 暫停，重連後重做第 {seq} 次")
                    self.emit("progress", {"n": self.done, "N": n_tot, "state": "paused", "msg": str(e)})
                    continue
                except TriggerTimeout as e:
                    if self._arb_on():                       # ARB：沒觸發也是結果（例 Brownout 沒造成 reset）
                        self.log(f"⚠ 第 {seq} 次：{e}（ARB {self._arb_txt}）→ 記為未觸發，換下一個")
                        self._summary_miss(seq, str(e))
                        self._tid_row(seq, "未觸發（沒存波形）", "")
                        self.done = seq
                        self.emit("captured", {"seq": seq, "N": n_tot, "missed": True, "msg": str(e), "arb": self._arb_txt,
                                               "nvme": getattr(self, "_nvme_last", None)})
                        seq += 1
                        self._reboot_between(seq - 1, n_tot)
                    else:
                        self.log(f"⚠ 第 {seq} 次：{e} → 重新 arm")
                    continue
                self.done = seq
                self.emit("captured", res)
                seq += 1
                self._reboot_between(seq - 1, n_tot)
        except Stopped:
            pass
        except Exception as e:  # noqa: BLE001
            self.log(f"✗ 擷取停止（錯誤）：{type(e).__name__}: {e}")
            self.emit("error", {"msg": str(e)})
        finally:
            try:
                self._flush_pending(final=True)
            except Exception:  # noqa: BLE001
                pass
            try:
                self._tid_finish()
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ TestID_結果.csv 寫入失敗：{e}")
            if self._arb_on():
                self._arb_safe("掉盤停止" if self._hold_output else "停止" if self.stop_evt.is_set() else "結束",
                               hold=self._hold_output)
            for ln in self.links.values():
                try:
                    if ln.up:
                        ln.w("STOP")
                except Exception:  # noqa: BLE001
                    pass
            self.log(f"■ 擷取結束：完成 {self.done}{'' if n_tot <= 0 else f' / {n_tot}'} 次"
                     + (f"，斷線空檔 {len(self.gaps)} 次（共 {sum(g[1] for g in self.gaps):.1f} s）" if self.gaps else "")
                     + f" → {self.run_dir}")
            rep = ""
            if c.get("html", True):                               # 12-02 使用者：「最後 export html」
                try:
                    from . import report as RP
                    rep = RP.build(self.run_dir, log=self.log)
                except Exception as e:  # noqa: BLE001
                    self.log(f"⚠ HTML 報告產生失敗：{type(e).__name__}: {e}")
            self.emit("finished", {"n": self.done, "N": n_tot, "dir": self.run_dir, "gaps": list(self.gaps), "report": rep})

    # ---------------------------------------------------------------- 12-05 示波器 P 量測（固定）
    def _pm_setup(self):
        """2026-12-05 使用者：「CH1–CH11 P measurement 示波器要 mean；CH9/10 要有 rise time、delta time」
        → 開始擷取時把固定的 P 列寫到兩台（pmeas.fixed_rows；8208HD P1–P8 Mean C1–C8；6104B P1–P3 Mean C1–C3、
        P4／P5 Rise C1 VIN／C2 VBUS、P6 Δ Time C1 → C2 90 %／90 %），開統計、送完讀回比對。cfg["pmeas"]=False 不送"""
        from . import pmeas as PM
        from .rails import NCH
        if not self.cfg.get("pmeas", True):
            return
        for ln in self.links.values():
            m = ln.model
            try:
                slots = PM.parse(PM.fixed_rows(m), m, NCH.get(m, 8))
                sim = bool(getattr(getattr(ln, "dev", None), "sim", False))
                bad = ln.call(lambda d, slots=slots, m=m, sim=sim: PM.setup(
                    d.w, None if sim else d.q, slots, PM.inst_max(m),
                    log=lambda t, m=m: self.log(f"{m}：{t}")))
                self._pm_slots[m] = slots
                if bad:
                    self.log(f"⚠ {m} P 量測讀回不符（擷取照常，示波器值可能不對）：{'；'.join(bad[:4])}")
            except Disconnected:
                raise
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ {m} P 量測設定失敗（擷取照常、改 PC 計算）：{type(e).__name__}: {e}")
                try:
                    self._pm_slots[m] = PM.parse(PM.fixed_rows(m), m, NCH.get(m, 8))
                except Exception:  # noqa: BLE001
                    pass

    def _pm_show(self):
        """每次 arm 前確認兩台的量測列有顯示（重連／別人按掉也會補回來；只送 ShowMeasure，不重設 P）"""
        if not self._pm_slots:
            return
        for ln in self.links.values():
            try:
                ln.call(lambda d: d.w("VBS 'app.Measure.ShowMeasure = True'"))
            except Disconnected:
                raise
            except Exception:  # noqa: BLE001
                pass

    def _pm_inst(self, seq, s_ok):
        """擷取完、截實圖前：讀兩台 Pn.out.Result.Value → {model: {p: 值}}"""
        from . import pmeas as PM
        out = {}
        for ln in self.links.values():
            m = ln.model
            slots = self._pm_slots.get(m) or []
            if not slots or (m == self.links["slave"].model and not s_ok):
                continue
            try:
                out[m] = ln.call(lambda d, slots=slots, m=m: PM.read(d.q, slots, PM.inst_max(m)))
            except Disconnected:
                raise
            except Exception as e:  # noqa: BLE001
                out[m] = {}
                self.log(f"⚠ 第 {seq} 次讀 {m} P 量測失敗：{type(e).__name__}: {e}")
        return out

    @staticmethod
    def _pm_labels(rows):
        """CSV 列 → 波形圖每個通道要標的 P 文字 {(model, ch): ["P1 Mean 0.84 V", …]}（示波器值優先，沒有用 PC 計算）"""
        from . import figs as FG
        from .rails import NAMES
        out = {}
        for r in rows or []:
            m = r["示波器"]
            sig = r["訊號"].split(" → ")[0]
            if sig not in NAMES.get(m, []):
                continue
            v = r["示波器值"] if r["示波器值"] is not None else r["PC 計算"]
            name = {"MEAN": "Mean", "RISE": "Rise", "DELTA_TIME": "Δt→" + r["訊號"].split(" → ")[-1]}.get(r["參數"], r["參數"])
            out.setdefault((m, NAMES[m].index(sig) + 1), []).append(f"{r['P']} {name} {FG.pm_text(v, r['單位'])}")
        return out

    def _pm_read(self, seq, t_trig, folder, pre, waves, s_ok, pm_inst=None):
        """每次擷取：兩台 Pn（示波器值，_pm_inst 先讀好）＋同一筆波形 PC 計算 → {pre}P量測.csv、run 層 P量測整理.csv；回傳列"""
        from . import pmeas as PM
        from .rails import NAMES
        if not self._pm_slots:
            return []
        if pm_inst is None:
            pm_inst = self._pm_inst(seq, s_ok)
        rows = []
        for ln in self.links.values():
            m = ln.model
            slots = self._pm_slots.get(m) or []
            if not slots or m not in pm_inst:
                continue
            inst = pm_inst.get(m) or {}
            wv = {ch: w for (mm, ch), w in waves.items() if mm == m}
            nm = NAMES.get(m, [])
            for r, sl in zip(PM.measure(slots, wv, inst), slots):
                sig = nm[sl["ch1"] - 1] if sl["ch1"] <= len(nm) else f"C{sl['ch1']}"
                if sl.get("ch2"):
                    sig += " → " + (nm[sl["ch2"] - 1] if sl["ch2"] <= len(nm) else f"C{sl['ch2']}")
                g = f"CH{PM.global_ch(m, sl['ch1'])}" + (f"→CH{PM.global_ch(m, sl['ch2'])}" if sl.get("ch2") else "")
                rows.append({"序號": seq, "時間": t_trig.strftime("%H:%M:%S"), "示波器": m, "P": f"P{r['p']}",
                             "CH": g, "訊號": sig, "參數": {"DTLEV": "DELTA_TIME"}.get(r["param"], r["param"]),
                             "單位": r["unit"], "示波器值": r["scope"], "PC 計算": r["pc"],
                             "差異 %": None if r["pct"] is None else round(r["pct"], 3), "比對": r["ok"]})
        if not rows:
            return rows

        def fmt(r):
            from . import figs as FG
            return FG.pm_text(r["示波器值"] if r["示波器值"] is not None else r["PC 計算"], r["單位"])
        tm = [f"{r['訊號']} {'Rise' if r['參數'] == 'RISE' else 'Δt'} {fmt(r)}" for r in rows if r["參數"] != "MEAN"]
        if tm:
            self.log(f"第 {seq} 次 P 量測：" + "、".join(tm))
        cols = list(rows[0])
        try:
            with open(os.path.join(folder, f"{pre}P量測.csv"), "w", newline="", encoding="utf-8-sig") as f:
                wr = csv.DictWriter(f, fieldnames=cols)
                wr.writeheader()
                wr.writerows(rows)
            self._pm_rows += rows
            with open(os.path.join(self.run_dir, "P量測整理.csv"), "w", newline="", encoding="utf-8-sig") as f:
                wr = csv.DictWriter(f, fieldnames=cols)
                wr.writeheader()
                wr.writerows(self._pm_rows)
        except OSError as e:
            self.log(f"⚠ P量測 CSV 寫入失敗：{e}")
        return rows

    def _all_links(self):
        return list(self.links.values()) + ([self.psu] if self._arb_on() else [])

    def _arb_on(self):
        return self.psu is not None and bool((self.cfg.get("arb") or {}).get("chans"))

    def _arb_safe(self, why, hold=False):
        a = self.cfg["arb"]
        chans = [x["ch"] for x in a["chans"]]
        keep = {x["ch"]: x["keep_v"] for x in a["chans"] if a.get("end") == "keep" and x.get("keep_v") is not None}
        from . import n6705 as N
        try:
            if self.psu.up and hold:
                self.psu.call(lambda d: N.abort(d, chans, output_off=False))
                self.log(f"N6705 停 ARB（{why}）：ABOR:TRAN，輸出維持不關（CH {chans}）— 保留現場，請手動確認／關閉輸出")
            elif self.psu.up:
                self.psu.call(lambda d: N.abort(d, chans, output_off=True, keep=keep))
                self.log(f"N6705 安全中止（{why}）：ABOR:TRAN → " + ("維持電壓 " + "、".join(f"CH{k} {v:g} V" for k, v in keep.items())
                                                                  if keep else "OUTP OFF") + f"（CH {chans}）")
            else:
                self.log(f"⚠ N6705 斷線，無法送安全中止（{why}）— 請手動確認輸出")
        except Exception as e:  # noqa: BLE001
            self.log(f"✗ N6705 安全中止失敗：{e} — 請手動按 N6705 Output Off")

    def _arb_build(self, seq, x):
        """這一次（seq）這個通道的 (case 索引, ArbConfig)"""
        from . import arbtpl as T
        a = self.cfg["arb"]
        ns = T.n_sweep(x["tpl"], x["p"])
        sel = [int(i) for i in (a.get("cases") or []) if 0 <= int(i) < ns]   # ② case 表勾選的（空 = 全部）
        if a.get("sweep_mode", "each") != "each":
            idx = None
        elif sel:
            idx = sel[(seq - 1) % len(sel)]
        else:
            idx = (seq - 1) % ns
        return idx, T.build(x["tpl"], x["p"], ch=x["ch"], idx=idx, name=x.get("label", ""))

    def _combo_limits(self, ms, ss, waves):
        """合併圖整輪固定的 (xlim s, ylim V)：
        時間 = 兩台示波器設定的畫面（LeCroy：中心 = -TRIG_DELAY、寬 10 格）聯集；
        電壓 = 這輪所有 case 的 ARB 最高電壓 × 1.1（沒有 ARB → 第一張的最大值），取 0.5 V 整數倍"""
        wins = []
        for ln in (ms, ss):
            try:
                td = _num(ln.q("TIME_DIV?")) or 0.0
                dl = _num(ln.q("TRIG_DELAY?")) or 0.0
            except Disconnected:
                raise
            except Exception:  # noqa: BLE001
                continue
            if td > 0:
                wins.append((-dl - 5 * td, -dl + 5 * td))
        xl = (min(a for a, _b in wins), max(b for _a, b in wins)) if wins else None
        top = 0.0
        if self._arb_on():
            try:
                from . import arbtpl as T
                for x in self.cfg["arb"]["chans"]:
                    ns = T.n_sweep(x["tpl"], x["p"])
                    for idx in range(max(ns, 1)):
                        top = max(top, _arb_levels(T.build(x["tpl"], x["p"], ch=x["ch"], idx=idx if ns else None))[2])
            except Exception:  # noqa: BLE001
                top = 0.0
        if top <= 0:
            units = self.cfg.get("units") or {}
            vals = [float(np.max(w[1])) for (m, ch), w in waves.items()
                    if (units.get(m) or {}).get(ch, "V") != "A" and len(w[1])]
            top = max(vals) if vals else 1.0
        yl = (-0.2, max(1.0, float(np.ceil(top * 1.1 / 0.5) * 0.5)))
        self.log(f"合併圖固定刻度：時間 {xl[0] * 1e3:.2f}～{xl[1] * 1e3:.2f} ms、電壓 {yl[0]:g}～{yl[1]:g} V" if xl
                 else f"合併圖固定刻度：電壓 {yl[0]:g}～{yl[1]:g} V（時間讀不到 → 依資料）")
        return xl, yl

    def _case_of(self, seq):
        """第 seq 次跑的是哪個 case → {"case_idx", "case_txt"}（沒有 ARB／全部一起掃 → 空）"""
        if not self._arb_on():
            return {}
        try:
            from . import arbtpl as T
            x = self.cfg["arb"]["chans"][0]
            idx, _cfg = self._arb_build(seq, x)
            if idx is None:
                return {}
            de = T.describe(x["tpl"], x["p"], idx)
            txt = " ".join(str(v) for v in (f"Case {de['case']}" if de.get("case") else "", de.get("case_label", "")) if v)
            return {"case_idx": idx, "case_txt": txt or de.get("sweep", "")}
        except Exception:  # noqa: BLE001
            return {}

    def _arb_prepare(self, seq):
        """arm 示波器之前：這次 ARB 從 0 V 開始、輸出可能還在高電壓 → 先下電（12-04 實機：下電放在 arm 之後，
        示波器被放電的下降沿觸發／佔掉，抓到的是放電不是 ramp）"""
        for x in self.cfg["arb"]["chans"]:
            _idx, cfg = self._arb_build(seq, x)
            self._pre_discharge(seq, x, cfg)

    def _arb_go(self, seq):
        """下載（這次的掃描值）→ 同一個 *TRG 啟動所有通道。回傳 (info dict, 長度 s)"""
        from . import arbtpl as T
        from . import n6705 as N
        from u2core import arbmodule as AM
        a = self.cfg["arb"]
        info, dur, txt = {"sweep_mode": a.get("sweep_mode", "each"), "channels": []}, 0.0, []
        self._arb_cfgs = []                                  # 這次的 ARB（報告的「ARB 波形」單張圖）
        for x in a["chans"]:
            idx, cfg = self._arb_build(seq, x)
            cmds = self.psu.call(lambda d, cfg=cfg, lb=x.get("label", ""): N.download(d, cfg, lb))
            self._arb_cfgs.append((x, cfg))
            d_s = float(AM.duration(cfg) or 0.0)
            dur = max(dur, d_s)
            de = T.describe(x["tpl"], x["p"], idx)
            info["channels"].append(dict(de, ch=x["ch"], label=x.get("label", ""), shape=cfg.shape, duration_s=d_s,
                                         repeat=cfg.repeat, scpi=cmds))
            txt.append(f"CH{x['ch']} {x.get('label', '')} {de['template_name']}" + (f" [{de['sweep']}]" if de.get("sweep") else ""))
        self.psu.call(lambda d: N.start(d, [x["ch"] for x in a["chans"]]))
        ends = {}
        for x, cfg in self._arb_cfgs:
            v0, v1, top = _arb_levels(cfg)
            self._arb_end[int(x["ch"])] = v1
            ends[int(x["ch"])] = (v1, top)
        # 所有 ARB 通道都停在 0 V（Ramp down 等）→ DUT 沒電，這次不認碟
        self._arb_off = bool(ends) and all(top > 0 and v1 <= LOW_FRAC * top for v1, top in ends.values())
        self._arb_txt = "；".join(txt)
        self._arb_info = info
        self.log(f"⚡ 第 {seq} 次 N6705 ARB 啟動：{self._arb_txt}（{dur * 1e3:.1f} ms）")
        return info, dur

    def _pre_discharge(self, seq, x, cfg):
        """ARB 從 0 V 開始（Ramp up 等），但輸出現在可能還在高電壓（第一個 case、手動開著、上一個 case 停在 VIN）
        → 先放電到 0 V 並停 off_s 秒，DUT 真的斷電後才跑（12-04 實機：只有 ARB 前 2 ms 的 0 V，VIN 只掉到 2.4 V）"""
        from . import n6705 as N
        v0, _v1, top = _arb_levels(cfg)
        ch = int(x["ch"])
        if top <= 0 or v0 > LOW_FRAC * top:
            return
        prev = self._arb_end.get(ch)
        if prev is not None and prev <= LOW_FRAC * top:
            return                                           # 上一個 case 已經停在 0 V
        hold = float(self.cfg["arb"].get("off_s", OFF_S_DEF))
        thr = LOW_FRAC * top
        v, waited = self.psu.call(lambda d: N.discharge(d, ch, thr, hold_s=hold, stop_evt=self.stop_evt))
        vt = "讀不到" if v is None else f"{v:.3f} V"
        ok = v is not None and v <= thr
        self.log(f"{'⏬' if ok else '⚠'} 第 {seq} 次 ARB 前先下電：CH{ch} 設 0 V、讀回 {vt}"
                 + (f"，停 {hold:g} s（DUT 完全斷電）" if ok else f"（{waited:.1f} s 內沒降到 {thr:.2f} V 以下）")
                 + " → 才跑這個 case")
        self._arb_end[ch] = v if v is not None else 0.0

    def _wait_links(self, seq, n_tot):
        down = [ln for ln in self._all_links() if not ln.up]
        if not down:
            return
        t0 = time.time()
        names = "、".join(ln.model for ln in down)
        self.log(f"⏸ 擷取暫停（第 {seq} 次前）：等 {names} 重連")
        self.emit("progress", {"n": self.done, "N": n_tot, "state": "paused", "msg": f"等 {names} 重連"})
        for ln in self._all_links():
            if not ln.wait_up(stop_evt=self.stop_evt):
                return
        gap = time.time() - t0
        self.gaps.append((seq, gap, names))
        self._gap_note = f"第 {seq} 次前斷線 {gap:.1f} s（{names}）"
        self.log(f"▶ 繼續擷取：{names} 已重連，空檔 {gap:.1f} s")

    # ---------------------------------------------------------------- 一次
    def _apply_trig(self, link):
        """把這次擷取快照的主觸發（預設 C8 VIN）寫到主示波器；示範模式改 SimBus.trig"""
        t = self.cfg.get("trig") or {}
        src = str(t.get("src") or "C8").split()[0]
        level = t.get("level")
        slope = str(t.get("slope") or "NEG").upper()
        if level is None:
            level = 0.9
        dev = getattr(link, "dev", None)
        if dev is not None and getattr(dev, "sim", False) and getattr(dev, "bus", None):
            dev.bus.set_trig(src, float(level), slope)
            return
        from . import pmeas as PM
        from . import settings as ST
        ch = PM.ch_of(src) or 8
        for cmd in ST.trigger_cmds(ch, level, slope):
            link.w(cmd)
        if slope == "EITHER":                       # 同 settings.write_trigger：WINDOW 沒生效 → VBS Either
            try:
                q = getattr(link, "q", None)
                if q is not None and ST.slope_q(q, ch) != "EITHER":
                    link.w(f'VBS \'app.Acquisition.Trigger.C{ch}.Slope = "Either"\'')
                    if ST.slope_q(q, ch) != "EITHER" and not getattr(self, "_slope_warned", False):
                        self._slope_warned = True
                        self.log(f"⚠ 主觸發 C{ch} 斜率讀回不是 Either（{ST.slope_q(q, ch) or '讀不到'}）")
            except Exception:  # noqa: BLE001
                pass

    ARB_PHASE = {"RAMP": "ARB Ramp 上電後", "BROWNOUT": "Brownout 恢復後", "ONOFFON": "ON-OFF-ON 的 ON 之後",
                 "SV3": "Test ID 3 ARB 結束後", "SV5": "Test ID 5 ARB 結束後", "SV10": "Test ID 10 準位停留後",
                 "SV11": "Test ID 11 再 ON 之後", "SV12": "Test ID 12 恢復後"}

    # ---------------------------------------------------------------- 沒觸發 → 強制擷取 ＋ Auto scale
    def _force(self, link, wait_s=FORCE_WAIT_S):
        """FRTR（FORCE_TRIGGER）：SINGLE 狀態下立刻擷取一筆 → 等 INR? / TRIG_MODE? 確認"""
        link.w("FRTR")
        return wait_trig(link, wait_s, self.stop_evt)

    def _autoscale(self, seq):
        """強制擷取後兩台 Auto scale（u2core.scopescale.auto_scale_channels；示範模式只記錄）"""
        plan = self.cfg.get("autoscale") or {}
        hold = self.cfg.get("vhold") or {}
        if hold:                         # 12-04「照目前儀器 H/V 設定值」：有讀回的 V/div → 還原成那組，不 Auto scale
            from . import settings as ST
            for ln in self.links.values():
                rows = hold.get(ln.model) or []
                if not rows:
                    continue
                units = (self.cfg.get("units") or {}).get(ln.model) or {}
                try:
                    bad = ln.call(lambda d, rows=rows, units=units, model=ln.model: ST.write_vdiv(d.w, d.q, model, rows, units))
                    self.log(f"強制擷取後還原 {ln.model} V/div（讀回的儀器設定）" + (f"：{'；'.join(bad)}" if bad else "：OK"))
                except Disconnected:
                    raise
                except Exception as e:  # noqa: BLE001
                    self.log(f"⚠ 還原 V/div 失敗（{ln.model}）：{type(e).__name__}: {e}")
            return
        if not plan:
            return
        for ln in self.links.values():
            chans = plan.get(ln.model) or []
            if not chans:
                continue
            try:
                from u2core.scopescale import auto_scale_channels
                from . import settings as ST
                units = (self.cfg.get("units") or {}).get(ln.model) or {}

                def job(d, chans=chans, units=units, model=ln.model):
                    auto_scale_channels(d.w, d.q, chans, verify=False)      # 示範模式送到模擬示波器（記住數值、可讀回）
                    return ST.read_vdiv(d.q, model, units)                  # 調完讀回 → GUI ③ 通道表
                rows = ln.call(job)
                self.log(f"Auto scale（第 {seq} 次強制擷取後）：{ln.model} {len(chans)} CH；讀回 "
                         + "、".join(f"C{r['ch']} {r['vdiv']:g}/div" for r in rows
                                    if r.get("vdiv") is not None and any(x["ch"] == r["ch"] for x in chans)))
                self.emit("vdiv", {"model": ln.model, "rows": rows})
            except Disconnected:
                raise
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ Auto scale 失敗（{ln.model}）：{type(e).__name__}: {e}")

    # ---------------------------------------------------------------- Test ID 結果表
    def _tid_info(self):
        chs = (self._arb_info or {}).get("channels") or []
        return chs[0] if chs and chs[0].get("test_id") else None

    @staticmethod
    def _rec(nv):
        if not nv:
            return "N/A", "沒有啟用自動認碟（NVMe rescan）"
        r = nv.get("result")
        if r == NV.OK:
            return "PASS", ""
        if r == NV.ERR:
            return "N/A", f"{r}：{nv.get('detail', '')}".strip("：")
        return "FAIL", f"{r}" + (f"：{nv['detail']}" if nv.get("detail") else "")

    def _tid_row(self, seq, how, folder):
        x = self._tid_info()
        if x is None:
            return
        rec, note = self._rec(self._nvme_last)
        self._tid_rows.append([seq, f"Test ID {x['test_id']}", x.get("case", ""), x.get("case_label", ""), x.get("point", ""),
                               how, rec, note, os.path.basename(folder) if folder else ""])
        self._tid_write()

    def _tid_write(self, extra=()):
        if not self._tid_rows and not extra:
            return
        with open(os.path.join(self.run_dir, "TestID_結果.csv"), "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(TID_HEAD)
            w.writerows(self._tid_rows)
            w.writerows(extra)

    def _tid_finish(self):
        """Test ID 11：表上 case 7–10（127 s 級，需 DUT UART 下 CAP test）本工具不跑 → 結果表列 N/A"""
        if not self._tid_rows or self._tid_rows[0][1] != "Test ID 11":
            return
        from . import arbtpl as T
        try:
            from u2core import vinsv as SV
            cases = [(no, f"t {SV.t_text(t_ms)}", pt) for no, t_ms, pt in SV.ID11_CASES if no >= 7]
        except Exception:  # noqa: BLE001
            cases = []
        done = {r[2] for r in self._tid_rows}
        extra = [["", "Test ID 11", no, cond, pt, "未執行", "N/A", T.ID11_NA_NOTE, ""]
                 for no, cond, pt in cases if no not in done]
        self._tid_write(extra)

    def _nvme_kick(self, seq, phase, delay_s):
        """上電事件：開背景執行緒做「等 settle → rescan → 判定」。沒啟用 → 什麼都不做（不連線、不 import paramiko）。"""
        if self._nv is None or not self._nv.enabled:
            return
        if self._nv.kick(seq, phase, delay_s):
            self.log(f"自動 rescan（第 {seq} 次，{phase}）：{delay_s:.1f} s 後在背景開始")

    def _nvme_gate(self, seq, res, prog=None, pre=False):
        """2026-12-02 使用者：「每個 test case loop 認到 NVMe 後再跑下個 test case loop 一直重複」→
        勾「認到才跑下一個」：這次判定不是 OK（掉盤／降速…）就一直 rescan，直到認到（OK）才回去跑下一個 case；
        超過「最多等」秒數還認不到 → 停止擷取（波形與檔案保留，N6705 輸出維持不關），結果記最後一次；
        nvme["gate_fail"] = "next"（12-04）→ 記 FAIL、繼續下一個 case（開始前沒認到一樣不開始）。"""
        cfg = self.cfg.get("nvme") or {}
        # 12-04 實機：預期 Gen5 x4、實際 Gen4 x4 → 「降速」；碟有認到，rescan／重開主機也不會變快，
        # 不再 rescan、不重開主機：照樣判 FAIL（降速／降寬），繼續跑
        seen = lambda r: (r or {}).get("result") == NV.OK or (  # noqa: E731
            (r or {}).get("found") and (r or {}).get("result") in (NV.DOWN_SPEED, NV.DOWN_WIDTH, NV.DOWN_BOTH, NV.SMART_WARN))
        if res is None or not cfg.get("gate") or seen(res) or self.stop_evt.is_set():
            return res
        try:
            limit = max(float(cfg.get("gate_s") or 120.0), 1.0)
        except (TypeError, ValueError):
            limit = 120.0
        t0, k, first = time.monotonic(), 0, res.get("result")
        while not self.stop_evt.is_set() and time.monotonic() - t0 < limit:
            k += 1
            if prog:
                prog("nvme", msg=f"還沒認到 NVMe（{res.get('result')}）→ 再 rescan 第 {k} 次，"
                                 f"已等 {time.monotonic() - t0:.0f}／{limit:.0f} s")
            self._nv.kick(seq, "等認到才跑下一個", 1.0)
            r2 = self._nv.wait(seq)
            if r2 is None:
                break
            res = r2
            if seen(res):
                break
        waited = time.monotonic() - t0
        nxt = str(cfg.get("gate_fail") or "stop") == "next"
        rb = None
        if not seen(res) and not self.stop_evt.is_set() and callable(cfg.get("reboot")) and (pre or nxt):
            rb = self._reboot_rescan(seq, prog)
            if pre and rb.get("ok") and seen(rb.get("res")):
                res = rb["res"]
                res["detail"] = ((res.get("detail") or "") + "（rescan 認不到 → PS_ON 重開測試主機後認到）").strip()
        if rb is not None and not pre:
            after = (rb.get("res") or {}).get("result") if rb.get("ok") else None
            res["reboot"] = {"ok": bool(rb.get("ok")), "msg": rb.get("msg", ""), "after": after}
        if seen(res):
            res["detail"] = ((res.get("detail") or "") + f"（第一次 {first}，再 rescan {k} 次、等 {waited:.0f} s 才認到）").strip()
            res["gate"] = {"first": first, "rescans": k, "wait_s": round(waited, 1)}
            self.log(f"✓ 第 {seq} 次：再 rescan {k} 次（{waited:.0f} s）認到 NVMe → 繼續下一個 case")
        elif not self.stop_evt.is_set() and not pre and nxt:
            # 2026-12-04 使用者：「ramp 超出一定值就會認不到 NVMe」→ 這正是要找的界線：記 FAIL、繼續下一個 case
            #（下一個 case ARB 會重新上電，不停、不留現場）
            rbt = ""
            if rb is not None:
                rbt = ("；PS_ON 重開測試主機後" + ({NV.OK: "認到 OK"}.get(res["reboot"]["after"], f"仍{res['reboot']['after'] or '認不到'}")
                                                  if rb.get("ok") else f"沒完成：{rb.get('msg', '')}"))
            res["detail"] = ((res.get("detail") or "") + f"（等 {waited:.0f} s、rescan {k} 次仍認不到 → 記 FAIL{rbt}、繼續下一個 case）").strip()
            res["gate"] = {"first": first, "rescans": k, "wait_s": round(waited, 1), "timeout": True, "next": True}
            self.gate_fails.append(seq)
            self.log(f"✗ 第 {seq} 次：等 {waited:.0f} s 仍認不到 NVMe → 記 FAIL，繼續下一個 case（下一個 case 重新上電）")
        elif not self.stop_evt.is_set():
            res["detail"] = ((res.get("detail") or "") + f"（等 {waited:.0f} s、rescan {k} 次仍認不到 → "
                             + ("不開始）" if pre else "停止）")).strip()
            res["gate"] = {"first": first, "rescans": k, "wait_s": round(waited, 1), "timeout": True}
            self._hold_output = True                       # 開始前沒認到：N6705 也不關輸出（沒下載 ARB）
            if pre:
                self.log(f"■ 開始前：等 {waited:.0f} s 仍認不到 NVMe → 不開始（N6705 沒下載 ARB、輸出不動）")
            else:
                self.log(f"■ 第 {seq} 次：等 {waited:.0f} s 仍認不到 NVMe → 停止擷取（波形與檔案已保留；N6705 輸出維持不關）")
            self.emit("nvme_drop", {"seq": seq, "nvme": res, "pre": pre})
            self.stop_evt.set()
        return res

    def _reboot_rescan(self, seq, prog=None):
        """12-04 使用者：「你可以透過 PS_ON relay 去讓主機重開」→ rescan 認不到時用 PS_ON 繼電器重開測試主機，
        回來後再 rescan 一次。DUT VIN 不動。→ {"ok", "msg", "res"}"""
        fn = (self.cfg.get("nvme") or {}).get("reboot")
        if prog:
            prog("nvme", msg="rescan 認不到 → PS_ON 繼電器重開測試主機")
        dut = self._dut_cycle_fn() if self._arb_on() and self.psu is not None else None
        try:
            ok, msg = fn(self.log, self.stop_evt, during_off=dut) if dut is not None else fn(self.log, self.stop_evt)
        except TypeError:                                    # 舊的 reboot 函式不收 during_off
            ok, msg = fn(self.log, self.stop_evt)
        except Exception as e:  # noqa: BLE001
            ok, msg = False, f"測試主機重開失敗：{type(e).__name__}: {e}"
        self.log(("✓ " if ok else "✗ ") + msg)
        if not ok or self.stop_evt.is_set():
            return {"ok": False, "msg": msg}
        self._nv.kick(seq, "重開測試主機後", 1.0)
        r2 = self._nv.wait(seq)
        if r2 is not None:
            self.log(f"{'✓' if r2.get('result') == NV.OK else '⚠'} 第 {seq} 次：重開測試主機後認碟 {r2.get('result')}"
                     f"　找到 {r2.get('found', 0)} 顆　link {r2.get('link') or '—'}")
        return {"ok": True, "msg": msg, "res": r2}

    def _reboot_between(self, seq, n_tot):
        """2026-12-04 使用者：「每次完一個 test case，就重開機上下一個 arb，不然會有 VBUS 存在 1 V 問題」
        （Host 開著時 PERST#／CLKREQ#／PEWAKE# 經 DUT 端 10 kΩ pull-up 反灌到 P_SB＝VBUS，DUT VIN 關了 VBUS 還停在約 1 V，
        DUT 沒有真的斷電）。→ 每個 case 結束、還有下一個 case：PS_ON 放開（主機整機斷電，反灌來源消失），
        斷電期間 DUT VIN 放電到 0 V 並停在 0 V，主機開機、連回來後才跑下一個 ARB。最後一個 case 不重開。"""
        cfg = self.cfg.get("nvme") or {}
        fn = cfg.get("reboot_each")
        if not callable(fn) or not self._arb_on() or self.stop_evt.is_set() or (n_tot > 0 and seq >= n_tot):
            return
        self.emit("progress", {"n": self.done, "N": n_tot, "seq": seq + 1, "state": "nvme",
                               "msg": f"第 {seq} 個 case 完 → PS_ON 重開測試主機（DUT VIN 0 V，避免 VBUS 殘留 1 V）"})
        self.log(f"⏻ 第 {seq} 個 case 完 → PS_ON 重開測試主機，主機斷電期間 DUT VIN 放電到 0 V（避免 PERST# 反灌 VBUS 約 1 V）")
        from . import n6705 as N
        chans = [int(x["ch"]) for x in (self.cfg.get("arb") or {}).get("chans") or []]

        def dut_off():
            out = []
            for ch in chans:
                try:
                    v, _t = self.psu.call(lambda d, ch=ch: N.discharge(d, ch, 0.1, hold_s=1.0, stop_evt=self.stop_evt))
                    self._arb_end[ch] = 0.0
                    out.append(f"CH{ch} 放電到 {'—' if v is None else f'{v:.3f}'} V、停在 0 V")
                except Exception as e:  # noqa: BLE001
                    out.append(f"CH{ch} 放電失敗：{e}")
            return ("⏬ 主機斷電期間 DUT VIN：" + "；".join(out)) if out else ""
        try:
            ok, msg = fn(self.log, self.stop_evt, during_off=dut_off if self.psu is not None and chans else None)
        except Exception as e:  # noqa: BLE001
            ok, msg = False, f"測試主機重開失敗：{type(e).__name__}: {e}"
        self.log(("✓ " if ok else "⚠ ") + msg + ("" if ok else " → 照樣跑下一個 case"))

    def _dut_cycle_fn(self):
        """12-04 實機 Test ID 10：80 % VIN 掉碟後，只重開主機（SSD 一直有電、沒 POR）之後每個 case 都認不到。
        → 主機斷電期間 DUT VIN 也放電到 0 V、停 1 s，再回到這個 case 結束時的電壓，SSD 跟主機一起重新開機。"""
        from . import n6705 as N
        chans = [int(x["ch"]) for x in (self.cfg.get("arb") or {}).get("chans") or []]
        if not chans:
            return None

        def run():
            out = []
            for ch in chans:
                back = self._arb_end.get(ch)
                if back is None:
                    continue
                try:
                    vt = self.psu.call(lambda d, ch=ch: N.discharge(d, ch, 0.1 * max(back, 0.5), hold_s=1.0))[0]
                    vb = self.psu.call(lambda d, ch=ch, back=back: N.set_dc(d, ch, back, output=True))
                    out.append(f"CH{ch} 放電到 {vt if vt is None else f'{vt:.3f}'} V、停 1 s → 回到 {back:g} V"
                               + (f"（讀回 {vb:.3f} V）" if vb is not None else ""))
                    self._arb_end[ch] = back
                except Exception as e:  # noqa: BLE001
                    out.append(f"CH{ch} 上下電失敗：{e}")
            return ("⏬ 主機斷電期間 DUT 也上下電：" + "；".join(out)) if out else ""
        return run

    def _nvme_precheck(self, n_tot=0):
        """2026-12-02 使用者：「每個 test case 跑前後都會認碟 PASS，再跑下個 test case?」→「開始前先認碟」。
        ARB＋勾「認到才跑」：第一個 case 跑之前先 rescan 一次；認到（OK）才開始，沒認到照同樣規則一直 rescan，
        超過「最多等」→ 不開始（N6705 不下載 ARB、不動輸出）。結果寫 nvme_開始前.json，當 link 基準。"""
        cfg = self.cfg.get("nvme") or {}
        if self._nv is None or not self._nv.enabled or not cfg.get("gate") or not cfg.get("pre", True) \
                or not self._arb_on() or self.stop_evt.is_set():
            return None
        prog = lambda st, **kw: self.emit("progress", dict({"n": 0, "N": n_tot, "seq": 0, "state": st}, **kw))  # noqa: E731
        prog("nvme", msg="開始前先認碟（rescan）")
        self.log("開始前先認碟：rescan → 認到 NVMe 才跑第一個 case")
        self._nv.kick(0, "開始前", 0.0)
        res = self._nv.wait(0)
        if res is None:
            if not self.stop_evt.is_set():
                res = {"result": NV.ERR, "found": 0, "detail": "開始前認碟沒有結果"}
        res = self._nvme_gate(0, res, prog, pre=True)
        if res is not None:
            res["pre"] = True
            try:
                with open(os.path.join(self.run_dir, "nvme_開始前.json"), "w", encoding="utf-8") as f:
                    json.dump(res, f, ensure_ascii=False, indent=1, default=str)
            except OSError:
                pass
            if res.get("result") != NV.OK and res.get("found"):
                self.log(f"⚠ 開始前認碟：找到 {res.get('found', 0)} 顆，但 {res.get('result')}（link {res.get('link') or '—'}"
                         f"、預期 {(self.cfg.get('nvme') or {}).get('expect') or '基準'}）→ 照樣開始，每個 case 會判 FAIL")
            if res.get("result") == NV.OK:
                self.log(f"✓ 開始前認碟 OK：找到 {res.get('found', 0)} 顆　link {res.get('link') or '—'} → 開始跑 case")
            self.emit("nvme_pre", {"nvme": res})
        return res

    def _nvme_collect(self, seq, prog=None):
        """等這一次的背景認盤結果 → 判定 dict（含 drives）；沒有做 → None。掉盤 + 勾「停止」→ 停止擷取、留住波形。"""
        self._nvme_last = None
        if self._nv is None or not self._nv.pending(seq):
            return None
        if prog:
            prog("nvme", msg="等測試主機 rescan 認盤")
        res = self._nv.wait(seq)
        res = self._nvme_gate(seq, res, prog)
        self._nvme_last = res
        if res is None:
            return None
        lvl = "✓" if res["result"] == NV.OK else "⚠"
        self.log(f"{lvl} 認盤（第 {seq} 次，{res.get('phase', '')}）：{res['result']}　找到 {res['found']} 顆"
                 f"　link {res.get('link') or '—'}" + (f"（基準 {res['baseline']}）" if res.get("baseline") else "")
                 + (f"　{res['detail']}" if res.get("detail") else "") + (f"　rescan {res['attempts']} 次" if res.get("attempts", 1) > 1 else ""))
        for d in res.get("drives") or []:
            self.log("  " + "　".join(f"{NH.COL_ZH[k]} {d.get(k) or '—'}" for k in NH.COLS))
        if res["result"] == NV.DROP and self._nv.n.get("stop_on_drop") and not self.stop_evt.is_set():
            self._hold_output = True
            self.log(f"■ 掉盤 → 停止連續擷取（第 {seq} 次的波形與檔案已保留；N6705 輸出維持不關）")
            self.emit("nvme_drop", {"seq": seq, "nvme": res})
            self.stop_evt.set()
        return res

    def once(self, seq, n_tot=0):
        c = self.cfg
        ms, ss = self.links["master"], self.links["slave"]
        # 12-04 使用者：「每個在跑 test case 沒有進度嗎?」→ 進度帶上這次是哪個 case（UI 標在 case 表、顯示已花時間）
        self._cur_case = self._case_of(seq)
        prog = lambda st, **kw: self.emit("progress", dict({"n": self.done, "N": n_tot, "seq": seq, "state": st},  # noqa: E731
                                                           **dict(self._cur_case, **kw)))
        if self._arb_on():
            self._arb_prepare(seq)                                 # 先下電（要的話），再 arm
        self._apply_trig(ms)
        self._pm_show()
        prog("arming")
        a_s = arm_single(ss, self.stop_evt)                        # 輔先 arm
        a_m = arm_single(ms, self.stop_evt)                        # 主再 arm
        if not a_s or not a_m:
            self.log(f"⚠ 第 {seq} 次 arm 未確認（輔 {a_s}、主 {a_m}）：TRIG_MODE? 沒讀到 SINGLE")
        settle = max(pretrig_s(ms), pretrig_s(ss))
        settle = settle + max(0.2, 0.05 * settle)
        if self.stop_evt.wait(settle):
            raise Stopped()
        arb_info, tmo = None, float(c.get("trig_timeout_s") or 0)
        if self._arb_on():
            prog("arb", msg="已 arm（輔 → 主）→ N6705 ARB 啟動")
            arb_info, dur = self._arb_go(seq)
            tmo = dur + 1.0
            if self._arb_off:
                if self._nv is not None and self._nv.enabled:
                    self.log(f"第 {seq} 次 ARB 結束在 0 V（下電 case，DUT 沒電）→ 這次不認碟")
            else:
                self._nvme_kick(seq, self.ARB_PHASE.get(c["arb"]["chans"][0].get("tpl"), "ARB 結束後"),
                                dur + (self._nv.n["settle_s"] if self._nv else 0.0))
        prog("waiting", msg="已 arm（輔 → 主），等觸發" + (f"（ARB {self._arb_txt}）" if arb_info else ""))
        forced = False
        if not wait_trig(ms, tmo, self.stop_evt):
            if not (arb_info and c.get("force_on_miss", True)):
                raise TriggerTimeout(f"等主觸發逾時 {tmo:g} s" + ("（ARB 跑完主都沒觸發）" if arb_info else ""))
            self.log(f"⚠ 第 {seq} 次：ARB 跑完 {tmo:g} s 內主沒觸發（{self._arb_txt}）→ 強制擷取（FRTR）並存波形")
            prog("waiting", msg="沒觸發 → 強制擷取")
            if not self._force(ms):
                raise TriggerTimeout(f"等主觸發逾時 {tmo:g} s，強制擷取（FRTR）也沒完成")
            forced = True
        self._trig_how = "未觸發 → 強制擷取" if forced else "主觸發"
        t_trig = _dt.datetime.now()
        s_ok = wait_trig(ss, 0.5 if forced else SLAVE_WAIT_S, self.stop_evt)
        if not s_ok and forced:
            s_ok = self._force(ss, SLAVE_WAIT_S)
        if not s_ok:
            self.log(f"⚠ 第 {seq} 次：主已觸發但輔 {SLAVE_WAIT_S:g} s 內沒觸發（檢查 主 AUX OUT → 輔 EXT BNC、輔有沒有 arm）")
        prog("reading", last=t_trig.strftime("%H:%M:%S"))
        wait_idle(ms)
        if s_ok:
            wait_idle(ss)
        folder = os.path.join(self.run_dir, f"{seq:04d}_{t_trig:%H%M%S}")
        os.makedirs(folder, exist_ok=True)
        pre = f"{seq:04d}_"
        files, waves, raws, pngs, idn = [], {}, {}, {}, {}
        # 12-05 使用者：「抓波形是以上 P 都要顯示一起抓」→ 先讀 Pn（等示波器把這筆的量測算完），再截實圖，畫面上就有這次的 P 值
        pm_inst = self._pm_inst(seq, s_ok)
        for role, ln in (("輔", ss), ("主", ms)):
            m = ln.model
            pngs[m] = ln.call(lambda d: d.screen_png())
            p = os.path.join(folder, f"{pre}{role}_{m}_實圖.png")
            with open(p, "wb") as f:
                f.write(pngs[m])
            files.append(p)
            idn[m] = getattr(ln.dev, "idn", "") if ln.dev is not None else ""
            if m == ss.model and not s_ok:
                continue
            for ch, nm in c["chans"][m]:
                raw = ln.call(lambda d, ch=ch: d.read_raw_wave(f"C{ch}"))
                t, y, meta = parse_wavedesc(raw)
                waves[(m, ch)] = (t, y)
                raws[(m, ch)] = (raw, meta, nm)
        # ---- 畫面：上下無縫實圖
        sp, mp = os.path.join(folder, f"{pre}輔_{ss.model}_實圖.png"), os.path.join(folder, f"{pre}主_{ms.model}_實圖.png")
        out = os.path.join(folder, f"{pre}畫面_上下.png")
        CP.save(out, "stack", sp, mp, right=c.get("trig_text", "") + f"　#{seq}  {t_trig:%H:%M:%S}",
                legend=c.get("legend", ""), slave_model=ss.model, master_model=ms.model)
        files.insert(0, out)
        fmt = c.get("fmt", {})
        # ---- 波形資料
        for (m, ch), (raw, meta, nm) in raws.items():
            role = "主" if m == ms.model else "輔"
            stem = os.path.join(folder, f"{pre}{role}_{m}_C{ch}_{nm}")
            if fmt.get("trc", True):
                with open(stem + ".trc", "wb") as f:
                    f.write(raw)
                files.append(stem + ".trc")
            if fmt.get("csv", True):
                t, y = waves[(m, ch)]
                np.savetxt(stem + ".csv", np.column_stack([t, y]), delimiter=",", fmt="%.9g",
                           header=f"time_s,{nm}_{meta.get('vunit', 'V')}", comments="")
                files.append(stem + ".csv")
        if fmt.get("npz", False):
            for m, role in ((ms.model, "主"), (ss.model, "輔")):
                d = {f"t_C{ch}": waves[(mm, ch)][0] for (mm, ch) in waves if mm == m}
                d.update({f"y_C{ch}": waves[(mm, ch)][1] for (mm, ch) in waves if mm == m})
                if d:
                    p = os.path.join(folder, f"{pre}{role}_{m}.npz")
                    np.savez_compressed(p, **d)
                    files.append(p)
        # ---- 報告圖（12-02 使用者：「波形和實圖要放進 HTML，且 ARB CASE 也要有單一張波形」）
        from . import figs as FG
        from .report import _uniq_join
        # ---- 12-05 示波器 P 量測（CH1–CH11 Mean、CH9／CH10 Rise、Δ Time VIN → VBUS）：示波器值 ＋ PC 計算 → CSV，並標在波形圖上
        pm_rows = []
        try:
            pm_rows = self._pm_read(seq, t_trig, folder, pre, waves, s_ok, pm_inst)
            if pm_rows:
                files.append(os.path.join(folder, f"{pre}P量測.csv"))
        except Disconnected:
            raise
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ 第 {seq} 次 P 量測失敗：{type(e).__name__}: {e}")
        try:
            FG.wave_png(waves, c["chans"], c.get("units") or {}, ss.model, ms.model, os.path.join(folder, f"{pre}波形.png"),
                        title=f"#{seq}　{t_trig:%H:%M:%S}　{c.get('trig_text', '')}", pm=self._pm_labels(pm_rows))
            files.append(os.path.join(folder, f"{pre}波形.png"))
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ 第 {seq} 次波形圖失敗：{type(e).__name__}: {e}")
        means = {}
        try:                                       # 12-04：主＋輔疊同一張（報告 Power On 圖）＋各通道最後 25 % 平均（Test Result 表）
            de0 = ((arb_info or {}).get("channels") or [{}])[0]
            ttl = f"#{seq}　" + (de0.get("case_label") or "") + f"　{t_trig:%H:%M:%S}"
            if getattr(self, "_combo_lim", None) is None:     # 整輪固定刻度（12-04：「每張圖位置不一樣」）
                self._combo_lim = self._combo_limits(ms, ss, waves)
            FG.combined_png(waves, c["chans"], c.get("units") or {}, ss.model, ms.model,
                            os.path.join(folder, f"{pre}波形_合併.png"), title=ttl,
                            xlim=self._combo_lim[0], ylim=self._combo_lim[1])
            files.append(os.path.join(folder, f"{pre}波形_合併.png"))
            means = FG.tail_means(waves, c["chans"])
        except Exception as e:  # noqa: BLE001
            self.log(f"⚠ 第 {seq} 次合併波形圖失敗：{type(e).__name__}: {e}")
        if arb_info and getattr(self, "_arb_cfgs", None):
            try:
                x, acfg = self._arb_cfgs[0]
                de = arb_info["channels"][0]
                FG.arb_png(acfg, os.path.join(folder, f"{pre}ARB波形.png"),
                           title=f"CH{x['ch']} {de.get('template_name', '')}　" + _uniq_join(
                               (f"Case {de['case']}" if de.get("case") else "", de.get("case_label", ""), de.get("sweep", ""))))
                files.append(os.path.join(folder, f"{pre}ARB波形.png"))
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ 第 {seq} 次 ARB 波形圖失敗：{type(e).__name__}: {e}")
        # ---- 上／下電方向（決定要不要自動認碟）＋ 各 rail Rise／Fall／Δt 整理表（12-02 簡化：不再存 P 量測、時序圖、突波雜訊、規格判比）
        sq_rows = []
        try:
            sq_rows = SQ.analyze(waves, None, ref=c.get("ref", "VIN"), direction="auto")
            dirn = SQ.direction_of(sq_rows)
        except Exception as e:  # noqa: BLE001
            dirn = ""
            self.log(f"⚠ 第 {seq} 次 rail 時序計算失敗：{type(e).__name__}: {e}")
        dtx = SQ.DIR_TXT.get(dirn, "")
        if sq_rows:
            self.rail_stats.add(sq_rows, seq)
            try:
                self.rail_stats.save_csv(os.path.join(self.run_dir, "rail_時序整理.csv"))
            except OSError as e:
                self.log(f"⚠ rail_時序整理.csv 寫入失敗：{e}")
        # ---- PJ2 設計對照圖（2026-12-03 使用者：「把 PJ2 each Vol mean／rail-rail 時序／SS time 帶入 UI 說明（用圖片表示）」）
        design_png = None
        if c.get("design_ref", True) and sq_rows:
            try:
                from . import designref as DR
                design_png = DR.png(os.path.join(folder, f"{pre}PJ2設計對照.png"), waves, sq_rows,
                                    title=f"#{seq} {t_trig:%H:%M:%S}" + (f"　{dtx}" if dtx else ""),
                                    demo=any(getattr(getattr(ln, "dev", None), "sim", False) for ln in (ms, ss)))
                files.append(design_png)
            except Exception as e:  # noqa: BLE001
                self.log(f"⚠ 第 {seq} 次 PJ2 設計對照圖失敗：{type(e).__name__}: {e}")
        # ---- 上電後自動 NVMe rescan（選用；背景執行，等結果再寫 summary）
        if not self._arb_on() and dirn == "up":
            self._nvme_kick(seq, "上電擷取後", max(self._nv.n["settle_s"] - (_dt.datetime.now() - t_trig).total_seconds(), 0.0)
                            if self._nv else 0.0)
        nvme_res = self._nvme_collect(seq, prog)
        info = {"seq": seq, "time": t_trig.isoformat(timespec="milliseconds"), "slave_triggered": s_ok,
                "idn": idn, "trig": c.get("trig_text", ""), "gap_before": self._gap_note,
                "channels": {m: c["chans"][m] for m in c["chans"]}, "direction": dtx, "means": means,
                "pmeas": pm_rows}
        if arb_info:
            info["arb"] = arb_info
        if nvme_res is not None:
            info["nvme"] = {k: v for k, v in nvme_res.items() if k != "drives"}
            info["nvme"]["drives"] = nvme_res.get("drives", [])
        p = os.path.join(folder, f"{pre}info.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(info, f, ensure_ascii=False, indent=1)
        files.append(p)
        self._summary(seq, t_trig, s_ok, folder, dtx, len(files))
        self._tid_row(seq, self._trig_how, folder)
        self._gap_note = ""
        if forced and c.get("autoscale_on_miss", True):
            self._autoscale(seq)
        self.log(f"✓ 第 {seq}{'' if n_tot <= 0 else f'/{n_tot}'} 次 {t_trig:%H:%M:%S}：存 {len(files)} 個檔 → {folder}"
                 + ("" if s_ok else "（輔未觸發）") + ("（未觸發 → 強制擷取）" if forced else "") + (f"；{dtx}" if dtx else ""))
        return {"forced": forced, "seq": seq, "N": n_tot, "time": t_trig.strftime("%H:%M:%S"), "folder": folder, "files": files,
                "stack": out, "pngs": {ss.model: sp, ms.model: mp}, "waves": waves, "slave_ok": s_ok, "direction": dirn,
                "rail_rows": self.rail_stats.rows(), "design_png": design_png, "pmeas": pm_rows,
                "nvme": getattr(self, "_nvme_last", None)}

    BASE_COLS = ["序號", "觸發時間", "方向", "觸發方式", "輔觸發", "檔案數", "資料夾", "備註"]
    ARB_COLS = ["ARB 通道", "ARB 範本", "ARB 掃描值", "ARB 參數"]

    def _head(self):
        return self.BASE_COLS + (self.ARB_COLS if self._arb_on() else []) + self._nvme_col_names()

    def _summary(self, seq, t_trig, s_ok, folder, dtx, nfiles):
        path = os.path.join(self.run_dir, "summary.csv")
        if self._sum_cols is None:
            self._sum_cols = self._head()
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                csv.writer(f).writerow(self._sum_cols)
            self._flush_pending()
        d = {"序號": seq, "觸發時間": t_trig.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3], "輔觸發": "Y" if s_ok else "N",
             "方向": dtx, "觸發方式": self._trig_how, "檔案數": nfiles, "資料夾": os.path.basename(folder), "備註": self._gap_note}
        d.update(self._arb_cols())
        d.update(self._nvme_cols())
        with open(path, "a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow([d.get(k, "") for k in self._sum_cols])

    def _arb_cols(self):
        if not self._arb_on() or not getattr(self, "_arb_info", None):
            return {}
        chs = self._arb_info["channels"]
        par = "；".join(f"CH{x['ch']} " + " ".join(f"{k}={x[k]}" for k in x
                                                    if k not in ("template", "template_name", "sweep", "ch", "label", "shape",
                                                                 "duration_s", "repeat", "scpi")) for x in chs)
        chlab = "；".join(
            (f"CH{x['ch']}" + (f" {x['label']}" if x.get("label") else "")).strip() for x in chs)
        return {"ARB 通道": chlab,
                "ARB 範本": "；".join(x["template_name"] for x in chs),
                "ARB 掃描值": "；".join(f"CH{x['ch']} {x.get('sweep', '')}" for x in chs if x.get("sweep")), "ARB 參數": par}

    NVME_BASE_COLS = ["NVMe 數", "NVMe 裝置", "NVMe 型號", "NVMe 序號", "NVMe 容量", "NVMe 韌體", "NVMe BDF", "NVMe Link"]

    def _nvme_col_names(self):
        """summary.csv 的 NVMe 欄：啟用自動 rescan 才有（NVMe 數 = 認到幾顆）。"""
        return (self.NVME_BASE_COLS + list(NV.CSV_COLS)) if (self._nv is not None and self._nv.enabled) else []

    def _nvme_cols(self):
        res = getattr(self, "_nvme_last", None)
        if not isinstance(res, dict):
            return {}
        d = NH.rows_for_csv(res.get("drives") or [])
        d.update(NV.csv_cols(res))
        return d

    def _summary_miss(self, seq, msg):
        """ARB 跑完主沒觸發：summary 一列（沒有檔案）。欄位還沒定（第一次就沒觸發）→ 先暫存，等第一個有資料的一列一起寫"""
        d = {"序號": seq, "觸發時間": _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3], "方向": "未觸發",
             "觸發方式": "未觸發（沒存波形）", "輔觸發": "N", "檔案數": 0, "備註": (msg + "；" + self._gap_note).strip("；")}
        d.update(self._arb_cols())
        if self._arb_on():
            self._nvme_collect(seq)
            d.update(self._nvme_cols())
        self._gap_note = ""
        self._pending.append(d)
        if self._sum_cols is not None:
            self._flush_pending()

    def _flush_pending(self, final=False):
        if not self._pending:
            return
        path = os.path.join(self.run_dir, "summary.csv")
        if self._sum_cols is None:
            if not final:
                return
            self._sum_cols = self._head()
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                csv.writer(f).writerow(self._sum_cols)
        with open(path, "a", newline="", encoding="utf-8") as f:
            for d in self._pending:
                csv.writer(f).writerow([d.get(k, "") for k in self._sum_cols])
        self._pending = []
