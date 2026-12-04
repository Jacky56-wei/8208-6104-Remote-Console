# -*- coding: utf-8 -*-
"""Keysight N6705 DC Power Analyzer：ARB 下載 / 啟動 / 安全中止（走 link.Link 背景自動連線 ＋ USB 自動重連）

指令沿用 Autotest_tool u2core.arbmodule（scpi / download / run_cmds）與 u2core.instruments.N6705C.safe_off：
  下載：ABOR:TRAN → ARB:FUNC:TYPE / SHAP → 形狀參數 → ARB:COUN → ARB:TERM:LAST → TRIG:ARB:SOUR BUS → SYST:ERR? / *OPC?
  啟動：OUTP ON,(@ch…) → INIT:TRAN (@ch…) → *TRG（多通道同一個 *TRG 同時開始）
  中止：ABOR:TRAN (@ch) → OUTP OFF,(@ch)（或 keep = 維持某電壓）
"""
from __future__ import annotations

import time

KNOWN_ADDR = {"N6705C": "USB0::0x2A8D::0x0F02::MY56010271::0::INSTR",
              "N6705B": "USB0::0x0957::0x0F07::MY53003861::0::INSTR"}
DEF_ADDR = KNOWN_ADDR["N6705C"]


class N6705:
    """實機（pyvisa）"""
    sim = False
    model = "N6705"

    def __init__(self, addr=DEF_ADDR, log=print, timeout_ms=10000):
        self.addr, self.log, self.timeout_ms = addr, log or (lambda *_: None), int(timeout_ms)
        self.inst, self.idn = None, ""

    def open(self):
        from . import visa as VI
        rm = VI.rm()
        try:
            inst = rm.open_resource(self.addr)
        except Exception as e:  # noqa: BLE001
            if not VI.is_not_found(e):
                raise
            got = VI.find(("0x2A8D", "0x0957"), lambda idn: "N67" in idn.upper(),        # 12-02：位址對不上 → 依 *IDN? 找
                          log=lambda t: self.log(f"[N6705] {self.addr} 找不到，{t}"))
            if not got:
                raise ConnectionError(f"USB 上找不到 N6705（{self.addr}）：確認電源開機、USB 線") from e
            self.addr = got
            inst = rm.open_resource(self.addr)
        inst.timeout = self.timeout_ms
        inst.read_termination = inst.write_termination = "\n"
        self.inst = inst
        self.idn = inst.query("*IDN?").strip()
        if "N67" not in self.idn.upper():
            self.close()
            raise RuntimeError(f"{self.addr} 回應 *IDN? = {self.idn!r}，不是 N6705")
        return self.idn

    def close(self):
        if self.inst is not None:
            try:
                self.inst.close()
            except Exception:  # noqa: BLE001
                pass
        self.inst = None

    def w(self, cmd):
        self.inst.write(cmd)

    def q(self, cmd):
        return self.inst.query(cmd).strip()

    def write(self, cmd):                  # arbmodule.download / robust.syst_err 用 write() / query()
        return self.w(cmd)

    def query(self, cmd):
        return self.q(cmd)

    def sim_load(self, cfg, label=""):
        pass


class SimN6705(N6705):
    """模擬 N6705：*TRG → 依「VIN」通道的 ARB 輸出算出兩台示波器的波形（lecroy.SimBus.arb_start）"""
    sim = True

    def __init__(self, addr=DEF_ADDR, log=print, bus=None):
        super().__init__(addr, log)
        self.bus = bus
        self.loaded, self.labels, self.armed, self.out = {}, {}, set(), {}
        self.dc = {}                      # 電源手動：VOLT 設定值（MEAS:VOLT? 讀回）
        self.mods = dict(SIM_MODS)        # 模擬插的模組（SYST:CHAN:MOD? 讀回）
        self.mode = {}                    # 各通道 transient 模式（VOLT:MODE；預設 FIX，同實機）
        self.errq = []                    # SYST:ERR? 錯誤佇列
        self.sent = []

    def _chk(self):
        if self.bus is not None and self.bus.is_down(self.model):
            self.inst = None
            from .lecroy import SimDisconnect
            raise SimDisconnect("VI_ERROR_TMO（模擬 USB 中斷：N6705）")
        if self.inst is None:
            from .lecroy import SimDisconnect
            raise SimDisconnect("VI_ERROR_CONN_LOST（模擬：N6705 尚未重新開啟）")

    def open(self):
        if self.bus is not None and self.bus.is_down(self.model):
            from .lecroy import SimDisconnect
            raise SimDisconnect(f"VI_ERROR_RSRC_NFOUND（模擬：{self.addr} 不在 USB 上）")
        self.inst = True
        self.idn = "Keysight Technologies,N6705C,SIM00000,(模擬)"
        return self.idn

    def close(self):
        self.inst = None

    def sim_load(self, cfg, label=""):
        self.loaded[int(cfg.channel)] = cfg
        self.labels[int(cfg.channel)] = label

    def _drive(self):
        """哪個通道接 DUT VIN：標籤有 VIN 的優先，否則最小通道"""
        chans = [c for c in sorted(self.armed) if c in self.loaded]
        if not chans:
            return None
        vin = [c for c in chans if "VIN" in str(self.labels.get(c, "")).upper()]
        return (vin or chans)[0]

    def w(self, cmd):
        self._chk()
        self.sent.append(cmd)
        c = cmd.strip().upper()
        chans = _chans(c)
        if c.startswith("INIT:TRAN"):
            bad = [ch for ch in chans if self.mode.get(ch, "FIX") != "ARB"]
            if bad:                       # 同實機 12-04：沒切 ARB 模式就 INIT → +309
                self.errq.append('+309,"Cannot initiate, voltage and current in FIXed mode; '
                                 f'No transient has been configured for group {bad[0]}."')
            self.armed |= set(chans) - set(bad)
        elif c.startswith(("VOLT:MODE", "CURR:MODE")):
            m = c.split()[1].split(",")[0] if len(c.split()) > 1 else "FIX"
            for ch in chans:
                self.mode[ch] = "ARB" if m.startswith("ARB") else "FIX"
        elif c.startswith("ABOR:TRAN"):
            self.armed -= set(chans)
            if self.bus is not None:
                self.bus.arb_abort()
        elif c.startswith("OUTP"):
            for ch in chans:
                self.out[ch] = c.split(",")[0].split()[-1] in ("ON", "1")
        elif c.startswith("VOLT ") and chans:
            try:
                for ch in chans:
                    self.dc[ch] = float(c.split()[1].split(",")[0])
            except (IndexError, ValueError):
                pass
        elif c == "*TRG":
            ch = self._drive()
            if ch is not None and self.bus is not None:
                from . import arbtpl as T
                tp, vp = T.profile(self.loaded[ch])
                self.bus.arb_start(tp, vp)
            self.armed.clear()

    def q(self, cmd):
        self._chk()
        c = cmd.strip().upper()
        if c == "*IDN?":
            return self.idn
        if c.startswith("SYST:ERR"):
            return self.errq.pop(0) if self.errq else '+0,"No error"'
        if c == "*OPC?":
            return "1"
        if c.startswith("OUTP?"):
            ch = (_chans(c) or [1])[0]
            return "1" if self.out.get(ch) else "0"
        if c.startswith("SYST:CHAN:MOD"):
            return ",".join(self.mods.get(ch, "") for ch in (_chans(c) or [1, 2, 3, 4]))
        if c.startswith("SYST:CHAN:LIST?"):
            return "(@" + ",".join(str(ch) for ch in sorted(self.mods)) + ")"
        if c.startswith("MEAS:VOLT?"):
            ch = (_chans(c) or [1])[0]
            return f"{self.dc.get(ch, 0.0) if self.out.get(ch) else 0.0:.4f}"
        return "0"


def _chans(c):
    import re
    m = re.search(r"\(@([\d,:]+)\)", c)
    if not m:
        return []
    out = []
    for part in m.group(1).split(","):
        if ":" in part:
            a, b = part.split(":")
            out += list(range(int(a), int(b) + 1))
        elif part:
            out.append(int(part))
    return out


def _AM():
    from u2core import arbmodule as AM
    return AM


def download(dev, cfg, label=""):
    """驗證 → 下載（u2core.arbmodule.download：SYST:ERR? / *OPC? 檢查）→ 把通道切到 ARB 模式。
    2026-12-04 實機：「+309, Cannot initiate, voltage and current in FIXed mode; No transient has been configured」
    → arbmodule.download 只下 ARB 參數，沒下 [SOUR:]VOLT:MODE ARB（N6705C 手冊：要先把 transient 模式設成 ARB
    才 INIT:TRAN）；通道停在 FIXed（例：電源手動 set_dc 設過 VOLT:MODE FIX、前面板 DC）→ INIT 失敗、26 個 case 一個都沒跑"""
    cmds = list(_AM().download(dev, cfg, trig="BUS", check=True))
    at = "CURR" if str(getattr(cfg, "arb_type", "VOLT")).upper().startswith("CURR") else "VOLT"
    if getattr(cfg, "shape", "") != "NONE":
        c = f"{at}:MODE ARB,(@{int(cfg.channel)})"
        dev.w(c)
        cmds.append(c)
        from u2core.robust import syst_err
        errs = syst_err(dev)
        if errs:
            raise RuntimeError(f"N6705 CH{int(cfg.channel)} 切 ARB 模式回報錯誤：" + "；".join(errs))
    dev.sim_load(cfg, label)
    return cmds


def start(dev, chans, output_on=True):
    """所有通道同一個 *TRG 同時開始；回傳送出的指令"""
    chans = sorted({int(c) for c in chans})
    if not chans:
        return []
    lst = ",".join(str(c) for c in chans)
    cmds = ([f"OUTP ON,(@{lst})"] if output_on else []) + [f"INIT:TRAN (@{lst})", "*TRG"]
    for c in cmds:
        dev.w(c)
    from u2core.robust import syst_err
    errs = syst_err(dev)
    if errs:
        raise RuntimeError("N6705 ARB 啟動回報錯誤：" + "；".join(errs))
    return cmds


PROBE_MS = 1500        # 開機偵測各通道時的短逾時（沒插模組的通道不回應，不要等滿 10 s）


def _short_q(dev, cmd, ms=PROBE_MS):
    """短逾時查詢：逾時 / 錯誤 → None；逾時後 viClear 清掉卡住的讀取，再讀 SYST:ERR? 清錯誤佇列"""
    inst = getattr(dev, "inst", None)
    if inst is None or getattr(dev, "sim", False):
        try:
            return str(dev.q(cmd)).strip()
        except Exception:  # noqa: BLE001
            return None
    old = inst.timeout
    try:
        inst.timeout = ms
        return str(inst.query(cmd)).strip()
    except Exception:  # noqa: BLE001
        try:
            inst.clear()
        except Exception:  # noqa: BLE001
            pass
        try:
            inst.write("*CLS")
        except Exception:  # noqa: BLE001
            pass
        return None
    finally:
        try:
            inst.timeout = old
        except Exception:  # noqa: BLE001
            pass


def probe_channels(dev):
    """逐一偵測 CH1–CH4（2026-12-04 實機：以前用 SYST:CHAN:LIST? 讀不到 → 當成 4 個通道都有 → 每 0.5 s 問
    OUTP? (@2/4) 沒回應 → 每 11 s 一次 VI_ERROR_TMO，N6705 一直「斷線→重連」，ARB 跑不了）。
    每個通道先問 SYST:CHAN:MOD? (@n)（N6705C 手冊 SYSTem:CHANnel:MODel?），讀不到再問 OUTP? (@n)；
    都用 1.5 s 短逾時，沒回應 = 沒插模組。→ (有模組的通道 tuple, {ch: 型號})；結果記在 dev 上，同一次連線只問一次。"""
    got = getattr(dev, "_probe", None)
    if got is not None:
        return got
    chans, mods = [], {}
    for ch in (1, 2, 3, 4):
        r = _short_q(dev, f"SYST:CHAN:MOD? (@{ch})")
        name = (r or "").strip().strip('"')
        if name and name.upper() not in ("0", "NONE", ""):
            chans.append(ch)
            mods[ch] = name
            continue
        o = _short_q(dev, f"OUTP? (@{ch})")
        if o is not None and o.split(",")[0].strip().upper() in ("0", "1", "ON", "OFF", "+0", "+1"):
            chans.append(ch)
    res = (tuple(chans) or (1, 2, 3, 4), mods)
    try:
        dev._probe = res
        dev._chans = res[0]
        dev._mods = mods
    except Exception:  # noqa: BLE001
        pass
    return res


def installed_channels(dev):
    """有插模組的通道（probe_channels）；同一次連線只偵測一次"""
    got = getattr(dev, "_chans", None)
    if got:
        return got
    return probe_channels(dev)[0]


SIM_MODS = {1: "N6762A", 2: "N6754A", 3: "N6762A", 4: "N6731B"}   # 示範模式的模組


def module_models(dev, chans=None):
    """各通道插的模組型號 {ch: 型號}（probe_channels 一起讀；2026-12-02 使用者：「CH1/CH2/CH3/CH4 那個輸出，模組名也要有」）"""
    got = getattr(dev, "_mods", None)
    if got is not None:
        return got
    return probe_channels(dev)[1]


def output_states(dev, chans=None):
    """各通道輸出 ON/OFF（OUTP? (@n) → 1/0）→ {ch: bool}；GUI 的「N6705 輸出」燈條每 0.5 s 問一次。
    只問有插模組的通道（沒插的通道 OUTP? 不回應 → VISA 逾時）"""
    out = {}
    for ch in (chans or installed_channels(dev)):
        r = str(dev.q(f"OUTP? (@{int(ch)})")).strip().upper()
        out[int(ch)] = r.split(",")[0] in ("1", "ON", "+1")
    return out


def abort(dev, chans, output_off=True, keep=None):
    """安全中止：ABOR:TRAN → OUTP OFF（keep = {ch: V} 改成維持電壓）。每個指令都試，錯誤收集後一起丟"""
    keep = keep or {}
    errs = []
    for ch in sorted({int(c) for c in chans} | set(keep)):
        cmds = [f"ABOR:TRAN (@{ch})"]
        if ch in keep:
            cmds.append(f"VOLT {float(keep[ch]):g},(@{ch})")
        elif output_off:
            cmds.append(f"OUTP OFF,(@{ch})")
        for c in cmds:
            try:
                dev.w(c)
            except Exception as e:  # noqa: BLE001
                errs.append(f"{c}：{e}")
    if errs:
        raise RuntimeError("；".join(errs))


def set_dc(dev, ch, volt, curr=None, output=None):
    """電源手動（2026-12-02 使用者：人工調整 POWER SUPPLY VOLTAGE，預設 0 V）：
    ABOR:TRAN → VOLT:MODE FIX → VOLT（→ CURR）（→ OUTP ON／OFF）→ 讀回 MEAS:VOLT?（讀不到 → None）。"""
    ch = int(ch)
    v = float(volt)
    if v < 0:
        raise ValueError("電壓不能是負的")
    cmds = [f"ABOR:TRAN (@{ch})", f"VOLT:MODE FIX,(@{ch})", f"VOLT {v:g},(@{ch})"]
    if curr is not None:
        cmds.append(f"CURR {float(curr):g},(@{ch})")
    if output is not None:
        cmds.append(f"OUTP {'ON' if output else 'OFF'},(@{ch})")
    for c in cmds:
        dev.w(c)
    try:
        return float(str(dev.q(f"MEAS:VOLT? (@{ch})")).split(",")[0])
    except (TypeError, ValueError):
        return None
    except Exception:  # noqa: BLE001
        return None


def discharge(dev, ch, thr_v, hold_s=1.0, max_s=6.0, stop_evt=None):
    """2026-12-04 實機：ramp up case 的 ARB 前面只有 2 ms 0 V，輸出原本在 3.3 V 時 DUT 電容放不掉
    （VIN 只掉到 2.4 V、CORE 沒掉 → DUT 根本沒斷電，主觸發 1.65 V 也沒過）。
    → 先設 0 V（輸出保持 ON，讓 N6705 下拉電路主動放電），等讀回 ≤ thr_v，再至少停 hold_s 秒（DUT 完全斷電）。
    回傳 (最後讀回 V 或 None, 實際等了幾秒)"""
    t0 = time.time()
    v = set_dc(dev, ch, 0.0, output=True)
    t_low = None
    while True:
        now = time.time()
        if v is not None and v <= thr_v and t_low is None:
            t_low = now
        if t_low is not None and now - t_low >= hold_s:
            break
        if now - t0 >= max_s:
            break
        if stop_evt is not None and stop_evt.wait(0.1):
            break
        if stop_evt is None:
            time.sleep(0.1)
        try:
            v = float(str(dev.q(f"MEAS:VOLT? (@{int(ch)})")).split(",")[0])
        except Exception:  # noqa: BLE001
            v = None
    return v, time.time() - t0


def wait_done(dev, seconds, stop_evt=None):
    """等 ARB 跑完（時間 = ARB 長度；可被 stop_evt 中斷）"""
    t_end = time.time() + max(float(seconds), 0.0)
    while time.time() < t_end:
        if stop_evt is not None and stop_evt.is_set():
            return False
        time.sleep(min(0.05, max(t_end - time.time(), 0)))
    return True
