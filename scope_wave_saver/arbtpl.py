# -*- coding: utf-8 -*-
"""N6705 ARB 範本（參數式，不用手動編點）→ Autotest_tool u2core.arbmodule.ArbConfig

使用者（t35u）：「ARB 設定可以直覺設定 ramp；brownout margin；instance on off on」
  RAMP      Ramp：起始 V → 結束 V，延遲、上升時間、停留、下降時間、結束停留
            → N6705 原生 Trapezoid（ARB:FUNC:SHAP TRAP；同 arbmodule.from_powercut 的 TRAP 參數）
  BROWNOUT  Brownout margin：標稱 V、掉到（V 或 % margin，可掃描 "-5%/-10%/-20%"）、掉落時間、下降 / 回升時間、
            間隔、重複次數 → 單一準位 = TRAP ＋ ARB:COUN；「全部放在同一個 ARB」= 各段 TRAP 轉 UDEF 串接（arbmodule.merge）
  ONOFFON   Instant ON-OFF-ON：ON 準位、先 ON 停留、OFF 時間（可掃描 "1ms/2ms/5ms"）、再 ON 停留、重複
            → User Defined 3 點（同 arbmodule ON-OFF-ON 磚、dutpower.cycle_config：ON → 0 V → ON，結束停在最後值）
掃描：每次擷取用下一個值（預設；一次 ARB = 一次擷取，序號對應掃描值）或全部放在同一個 ARB。
數值可帶單位（2ms、100u、12 V），用 arbmodule.parse_num（與 N6705 前面板一樣）。

Test ID（2026-11-29 使用者：「這個 UI tool 定義給 3/5/10/11/12 用即可」）— 波形用 Autotest_tool u2core.vinsv／resetprofile 產生：
  SV3   Voltage ramp：每個 t1（官方 13 個 1.65 ms–5 s）各一次 Ramp up、Ramp down（vinsv.ramp_config）
  SV5   Reset IC：Falling 階梯（VIN → 結束 V）、Rising 階梯（0 → 結束 V），每階 = 步階 V × 停留（STA；預設 resetprofile.PARAMS）
  SV10  Voltage margin：80–120 % 每個準位一次（vinsv.margin_levels；12 V 用表列電壓），停留後維持該準位
  SV11  Instant ON/OFF：0 V OFF → VIN 維持 t → 0 V 2 s → VIN（vinsv.instant_steps；case 1–6，7–10 需 DUT UART → N/A）
  SV12  Brownout：intermediate potential 4 個 pattern（vinsv.id12_pattern_steps，6 V／3.3 V 板 1.65 V，cycle 預設 10）
"""
from __future__ import annotations

import re

TEMPLATES = [("NONE", "不使用"), ("RAMP", "Ramp（上升 / 下降）"), ("BROWNOUT", "Brownout margin（掉電壓）"),
             ("ONOFFON", "Instant ON-OFF-ON"),
             ("SV3", "Test ID 3 · Voltage ramp"), ("SV5", "Test ID 5 · Reset IC"), ("SV10", "Test ID 10 · Voltage margin"),
             ("SV11", "Test ID 11 · Instant ON/OFF"), ("SV12", "Test ID 12 · Brownout"),
             ("CUSTOM", "自訂 ARB（N6705 全形狀）")]
TPL_NAME = dict(TEMPLATES)

# (key, 顯示, 預設, 單位, 可掃描)
VIN_DEF = "3.3"      # 12-04 使用者：「VIN 標稱 3.3 用來 default」（PJ2 M.2）；U.2 要自己改 12
FIELDS = {
    "RAMP": [("v0", "起始", "0", "V", False), ("v1", "結束", "12", "V", False), ("t0", "延遲", "2ms", "s", False),
             ("tr", "上升時間", "1ms", "s", False), ("th", "停留", "20ms", "s", False), ("tf", "下降時間", "1ms", "s", False),
             ("te", "結束停留", "2ms", "s", False), ("n", "重複", "1", "n", False)],
    "BROWNOUT": [("vn", "標稱", "12", "V", False), ("dip", "掉到（V 或 %）", "-10%/-20%/-50%", "", True),
                 ("td", "掉落時間", "1ms", "s", False), ("te", "下降 / 回升", "100u", "s", False),
                 ("t0", "前段停留", "2ms", "s", False), ("ti", "間隔（回到標稱）", "10ms", "s", False),
                 ("n", "重複", "1", "n", False)],
    "ONOFFON": [("von", "ON 準位", "12", "V", False), ("t0", "先 ON 停留", "2ms", "s", False),
                ("toff", "OFF 時間", "1ms/2ms/5ms", "s", True), ("t1", "再 ON 停留", "20ms", "s", False),
                ("n", "重複", "1", "n", False)],
    # ---- Test ID（2026-11-29 使用者：「這個 UI tool 定義給 3/5/10/11/12 用即可」）
    # 波形直接用 Autotest_tool u2core.vinsv／resetprofile 的函式產生（與 All in Test tool 同一套定義）；
    # 每個 case 一次 ARB ＝ 一次擷取，「⇄」欄位用 / 分隔、逐 case 跑。
    "SV3": [("vin", "VIN 標稱", VIN_DEF, "V", False),
            ("t1", "t1 Ramp 時間（ms）", "1.65/3.3/7.7/16.5/33/49.5/66/99/165/330/1650/3300/5000", "", True),
            ("dir", "方向", "上+下", "", False)],
    # 12-04 起預設 = u2core.resetprofile.PARAMS["M2"]（Falling 3.3 → 2.3 V、Rising 0 → 3.3 V、粗步階 0.1 V）；U.2 改 12／4／9／0.5
    "SV5": [("vin", "VIN 標稱", VIN_DEF, "V", False), ("v1", "Falling 結束", "2.3", "V", False),
            ("rv1", "Rising 結束", "3.3", "V", False), ("step", "步階", "0.1", "V", False), ("dwell", "每階停留", "20ms", "s", False)],
    # 12-04 使用者人工報告：90／92.5／95／100／105／107.5／110 %，每個準位都是 0 V → 該電壓「冷開機」（Power On）
    "SV10": [("vin", "VIN 標稱", VIN_DEF, "V", False),
             ("pct", "VIN margin %", "90/92.5/95/100/105/107.5/110", "", True),
             ("dwell", "每個準位停留", "3s", "s", False)],
    "SV11": [("vin", "VIN 標稱", VIN_DEF, "V", False), ("t", "t ON 時間（ms）", "10/20/30/40/150/250", "", True),
             ("off", "OFF 時間", "2s", "s", False)],
    "SV12": [("vin", "VIN 標稱", VIN_DEF, "V", False), ("pat", "Pattern", "1/2/3/4", "", True),
             ("cyc", "Cycle 次數", "10", "n", False)],
}
TESTIDS = ("SV3", "SV5", "SV10", "SV11", "SV12")
SV10_OFF_S = 0.1     # Test ID 10 每個 case 開頭的 0 V（之後直接上到 margin 電壓）
# 2026-12-02 使用者：「做一個 6705 ARB 設定頁面 不局限 test id」→ CUSTOM：參數 p = {"cfg": ArbConfig.to_dict()}，
#   由 GUI 的 N6705 ARB 設定頁（u2core.arbmodule.ArbPanel：Step／Ramp／Staircase／Pulse／Trapezoid／Sine／Exp／
#   User Defined／Constant Dwell／Sequence，與 N6705 前面板 Arb Selection 相同）編輯；一次 ARB = 一次擷取。
FIELDS["CUSTOM"] = []
# 主觸發斜率（12-04 起主 C8 VIN）：Ramp／Reset 階梯上下都有 → Either；其他 → Falling
TID_SLOPE = {"SV3": "EITHER", "SV5": "EITHER", "SV10": "POS", "SV11": "NEG", "SV12": "NEG"}   # 12-04：Test ID 10 改 Power On → RSTn ↑
ID11_NA_NOTE = "N/A：case 7–10（127 s 級）要從 DUT UART 下「CAP test」，本工具沒有 DUT UART → 請用 All in Test tool 跑"


def _AM():
    from u2core import arbmodule as AM
    return AM


def num(text, unit=""):
    return _AM().parse_num(text, unit)


def values(text):
    """'1ms/2ms/5ms' 或 '1ms,2ms' → 字串清單"""
    s = str(text or "").replace("，", "/").replace(",", "/").replace(";", "/")
    return [x.strip() for x in s.split("/") if x.strip()]


def dip_volts(tok, vn):
    """'-10%' / '10%' → 標稱 × (1 − 10 %)；'90%' 以上也當 margin（|%|）；'10.8' → 10.8 V"""
    t = str(tok).strip()
    if t.endswith("%"):
        p = abs(float(t[:-1]))
        return vn * (1 - p / 100.0)
    return num(t, "V")


def _SV():
    from u2core import vinsv as SV
    return SV


def _ms_list(text):
    return [float(x.replace("ms", "").strip()) / 1000.0 for x in values(text)]


def _keep_last(c):
    """ARB 結束停在最後值（Ramp down 停 0 V、Ramp up 停 VIN）→ 上／下交替跑時下一個 case 從對的電壓開始，
    不會先跳回 DC 準位（N6705 預設 ARB 結束回 DC = 一次多餘的瞬間上電）"""
    c.last_value = True
    return c


def tid_cases(tpl, p):
    """Test ID → [{"case", "label", "point", "make": fn(ch) → ArbConfig}]（每個 case 一次 ARB）"""
    SV = _SV()
    vin = num(p.get("vin", 12), "V") or 12.0
    out = []
    if tpl == "SV3":
        dirs = {"上": ["up"], "下": ["down"]}.get(str(p.get("dir", "")).strip(), ["up", "down"])
        k = 0
        for t1 in _ms_list(p.get("t1", "")):
            for d in dirs:
                k += 1
                lab = f"t1 {t1 * 1e3:g} ms {'Ramp up' if d == 'up' else 'Ramp down'}"
                out.append({"case": k, "label": lab, "point": f"0 V {'→' if d == 'up' else '←'} {vin:g} V",
                            "make": lambda ch, t1=t1, d=d: _keep_last(SV.ramp_config(d, t1, vin=vin, channel=ch))})
        return out
    if tpl == "SV5":
        import math
        AM = _AM()
        step = abs(num(p.get("step", 0.5), "V")) or 0.5
        dwell = num(p.get("dwell", "20ms"), "s")
        if dwell <= 0:
            raise ValueError("Test ID 5 每階停留要 > 0")

        def stair(ch, v0, v1):
            n = max(1, int(math.ceil(abs(v1 - v0) / step - 1e-9)))
            c = AM.ArbConfig(channel=ch, shape="STA", name="SV5", dc_value=vin, repeat=1, last_value=True)
            for k_, v_ in (("v0", v0), ("v1", v1), ("t0", SV.TOOL_DWELL_S), ("t1", n * dwell), ("t2", SV.TOOL_DWELL_S), ("n", n)):
                c.set(k_, v_)
            return c
        v1, rv1 = num(p.get("v1", 4), "V"), num(p.get("rv1", 9), "V")
        nf = max(1, int(math.ceil(abs(vin - v1) / step - 1e-9)))
        nr = max(1, int(math.ceil(abs(rv1) / step - 1e-9)))
        out.append({"case": 1, "label": f"Falling {vin:g} → {v1:g} V（{nf} 階）", "point": "RSTn H→L（PRST falling）",
                    "make": lambda ch: stair(ch, vin, v1)})
        out.append({"case": 2, "label": f"Rising 0 → {rv1:g} V（{nr} 階）", "point": "RSTn L→H（PRST rising）",
                    "make": lambda ch: stair(ch, 0.0, rv1)})
        return out
    if tpl == "SV10":
        dwell = num(p.get("dwell", "3s"), "s")
        for k, lv in enumerate(SV.margin_levels(",".join(values(p.get("pct", ""))), vin), 1):
            v = float(lv["vin"])
            # 12-04：0 V（100 ms）→ 該電壓停 dwell（Power On 冷開機）；前一個 case 停在高電壓 → 擷取前自動先放電 1 s
            out.append({"case": k, "label": f"{lv['pct']:g} % = {v:g} V", "point": f"VIN {lv['label']}（0 V → Power On）",
                        "make": lambda ch, v=v, pct=lv["pct"]: SV._udef("SV10", [[0.0, SV10_OFF_S, 0, "OFF"],
                                                                                [v, dwell, 0, f"VIN {pct:g} %"]], ch, v, True)})
        return out
    if tpl == "SV11":
        off = num(p.get("off", "2s"), "s")
        pts = {round(t_ms / 1000.0, 9): (no, pt) for no, t_ms, pt in SV.ID11_CASES}
        for k, t in enumerate(_ms_list(p.get("t", "")), 1):
            no, pt = pts.get(round(t, 9), (None, f"t {t * 1e3:g} ms（使用者填入，非表上 case）"))
            # 前面先 0 V（OFF 時間）→ ON 的那一刻 = t 計時起點（同 vinsv.id11_captest_config「VIN OFF 2 s → ON」）
            steps = lambda t=t, pt=pt: ([[0.0, off, 0, "OFF（t 計時起點前）"]]
                                        + SV.instant_steps(t, off_s=off, vin=vin, point=pt))
            out.append({"case": no if no is not None else k, "label": f"t {t * 1e3:g} ms", "point": pt,
                        "make": lambda ch, steps=steps: SV._udef("SV11", steps(), ch, vin, True)})
        return out
    if tpl == "SV12":
        cyc = SV.id12_cycles(p.get("cyc", ""))
        pats = {no: (nm, hold, c) for no, nm, hold, c in SV.ID12_PATTERNS}
        for tok in values(p.get("pat", "")):
            no = int(float(tok))
            if no not in pats:
                raise ValueError(f"Test ID 12 pattern 只有 1–4：{tok}")
            nm, hold, c = pats[no]
            out.append({"case": no, "label": nm, "point": nm,
                        "make": lambda ch, no=no, nm=nm, hold=hold, c=c: SV._udef(
                            "SV12", SV.id12_pattern_steps(no, nm, hold, c, cyc, vin=vin), ch, vin, True)})
        return out
    return out


def custom_cfg(p, ch=None, name=""):
    """CUSTOM 參數 → ArbConfig（通道以 GUI 選的輸出通道為準；連續模式不能配擷取 → ValueError）"""
    AM = _AM()
    d = (p or {}).get("cfg")
    if not d:
        raise ValueError("自訂 ARB 還沒設定")
    c = d.copy() if isinstance(d, AM.ArbConfig) else AM.ArbConfig.from_dict(d)
    if c.shape == "NONE":
        raise ValueError("自訂 ARB 形狀是「不使用」")
    if c.continuous:
        raise ValueError("自訂 ARB 是 Continuous（連續）：擷取要知道 ARB 長度，請改 Repeat Count")
    if ch is not None:
        c.channel = int(ch)
    if name:
        c.name = name
    return c


def n_sweep(tpl, p):
    if tpl == "CUSTOM":
        return 1
    if tpl in TESTIDS:
        return max(1, len(tid_cases(tpl, p)))
    for k, _lb, _d, _u, sw in FIELDS.get(tpl, []):
        if sw:
            return max(1, len(values(p.get(k, ""))))
    return 1


def case_override(p, idx):
    """2026-12-02 使用者：「每個 test case ARB 可匯出編輯跟匯入」→ p["override"] = {"<idx>": ArbConfig.to_dict()}"""
    d = (p or {}).get("override") or {}
    return d.get(str(idx)) or d.get(idx)


def case_rows(tpl, p):
    """② case 表：[(idx, Case 編號, 條件, Point, 長度 s, 已匯入／編輯)]；不是 Test ID／自訂 → 依掃描欄位一個值一列"""
    AM = _AM()
    out = []
    if tpl in TESTIDS:
        for i, c in enumerate(tid_cases(tpl, p)):
            try:
                d = float(AM.duration(build(tpl, p, ch=1, idx=i)) or 0.0)
            except Exception:  # noqa: BLE001
                d = None
            out.append((i, c["case"], c["label"], c.get("point", ""), d, bool(case_override(p, i))))
        return out
    for i in range(n_sweep(tpl, p)):
        try:
            d = float(AM.duration(build(tpl, p, ch=1, idx=i)) or 0.0)
        except Exception:  # noqa: BLE001
            d = None
        out.append((i, i + 1, sweep_label(tpl, p, i) or TPL_NAME.get(tpl, tpl), "", d, False))
    return out


def case_csv_name(tpl, case_no):
    """匯出檔名：TestID11_Case03.csv（匯入時用檔名的 Case 編號對回去）"""
    tid = TPL_NAME.get(tpl, tpl).split("·")[0].replace("Test ID", "TestID").replace(" ", "")
    return f"{tid}_Case{int(case_no):02d}.csv"


def case_no_from_name(path):
    import os as _os
    m = re.search(r"case[ _-]*0*(\d+)", _os.path.basename(str(path)), re.I)
    return int(m.group(1)) if m else None


def sweep_label(tpl, p, idx):
    if tpl in TESTIDS:
        cs = tid_cases(tpl, p)
        if not cs or idx is None:
            return ""
        c = cs[idx % len(cs)]
        return f"Case {c['case']} {c['label']}"
    for k, lb, _d, _u, sw in FIELDS.get(tpl, []):
        if sw:
            vs = values(p.get(k, ""))
            if vs:
                return f"{lb} {vs[idx % len(vs)]}"
    return ""


def build(tpl, p, ch=1, idx=None, name=""):
    """範本 ＋ 參數 → ArbConfig。idx = 掃描第幾個值（None = 全部串在同一個 ARB）"""
    AM = _AM()
    if tpl == "CUSTOM":
        return custom_cfg(p, ch=ch, name=name)
    if tpl in TESTIDS:                                 # Test ID：一個 case 一次 ARB（idx None → 第 1 個 case）
        cs = tid_cases(tpl, p)
        if not cs:
            raise ValueError(f"{TPL_NAME[tpl]}：沒有任何 case")
        i = (idx or 0) % len(cs)
        o = case_override(p, i)
        if o:                                          # 這個 case 的 ARB 已匯入／編輯過（N6705 CSV 或設定頁）
            return custom_cfg({"cfg": o}, ch=ch, name=name or f"{TPL_NAME[tpl]} Case {cs[i]['case']}")
        c = cs[i]["make"](ch)
        c.name = name or c.name
        return c
    if tpl == "RAMP":
        c = AM.ArbConfig(channel=ch, shape="TRAP", last_value=True, dc_value=num(p["v0"], "V"),
                         repeat=max(1, int(num(p.get("n", 1)))), name=name or "Ramp")
        c.params["TRAP"] = {"v0": num(p["v0"], "V"), "v1": num(p["v1"], "V"), "t0": num(p["t0"], "s"),
                            "t1": num(p["tr"], "s"), "t2": num(p["th"], "s"), "t3": num(p["tf"], "s"), "t4": num(p["te"], "s")}
        return c
    if tpl == "BROWNOUT":
        vn = num(p["vn"], "V")
        dips = [dip_volts(x, vn) for x in values(p["dip"])] or [vn]
        use = dips if idx is None else [dips[idx % len(dips)]]
        rep = max(1, int(num(p.get("n", 1))))
        segs = []
        for v in use:
            c = AM.from_powercut(vn, v, num(p["te"], "s"), num(p["td"], "s"), t_start=num(p["t0"], "s"),
                                 t_end=num(p["ti"], "s"), ch=ch, name=f"Brownout {v:g} V")
            segs.append((f"{v:g} V（{(v / vn - 1) * 100:+.0f} %）" if vn else f"{v:g} V", c, 1))
        if len(segs) == 1:
            c = segs[0][1]
            c.repeat, c.name = rep, name or c.name
            return c
        m = AM.merge(segs * rep, ch=ch, name=name or "Brownout margin")
        m.last_value, m.dc_value = True, vn
        return m
    if tpl == "ONOFFON":
        von = num(p["von"], "V")
        offs = [num(x, "s") for x in values(p["toff"])] or [1e-3]
        use = offs if idx is None else [offs[idx % len(offs)]]
        steps = []
        for t in use:
            steps += [[von, num(p["t0"], "s"), 0, "ON"], [0.0, t, 0, f"OFF {t * 1e3:g} ms"], [von, num(p["t1"], "s"), 0, "ON"]]
        c = AM.ArbConfig(channel=ch, shape="UDEF", steps=steps, last_value=True, dc_value=von,
                         repeat=max(1, int(num(p.get("n", 1)))), name=name or "Instant ON-OFF-ON")
        return c
    return None


def describe(tpl, p, idx=None):
    """info.json / summary 用的參數說明"""
    d = {"template": tpl, "template_name": TPL_NAME.get(tpl, tpl)}
    d.update({k: str(p.get(k, "")) for k, *_r in FIELDS.get(tpl, [])})
    if tpl == "CUSTOM":
        try:
            AM = _AM()
            c = custom_cfg(p)
            d["shape"] = AM.SHAPE_NAME.get(c.shape, c.shape)
            if c.shape in AM.PARAMS:
                d["params"] = " ".join(f"{k}={v:g}" if isinstance(v, (int, float)) else f"{k}={v}"
                                       for k, v in c.shape_params().items())
            else:
                d["points"] = len(AM.to_udef(c))
            d.update({"repeat": c.repeat, "after": "Last Arb Value" if c.last_value else f"DC {c.dc_value:g}"})
        except Exception as e:  # noqa: BLE001
            d["error"] = str(e)
    if idx is not None and n_sweep(tpl, p) > 1:
        d["sweep"] = sweep_label(tpl, p, idx)
    if tpl in TESTIDS:
        cs = tid_cases(tpl, p)
        c = cs[(idx or 0) % len(cs)] if cs else {}
        d.update({"test_id": int(tpl[2:]), "case": c.get("case"), "case_label": c.get("label", ""),
                  "point": c.get("point", "")})
        if idx is not None and cs and case_override(p, (idx or 0) % len(cs)):
            d["edited"] = "ARB 已匯入／編輯（不是 Test ID 預設）"
    return d


def vmax(tpl, p):
    """所有 case 的最高輸出電壓（Auto scale 的 VIN 範圍；Test ID 10 120 % = 14.4 V）"""
    best = 0.0
    for idx in range(n_sweep(tpl, p)):
        try:
            _t, v = preview(build(tpl, p, idx=idx))
            best = max(best, max(v) if v else 0.0)
        except Exception:  # noqa: BLE001
            pass
    return best


def preview(cfg):
    """→ (t[], v[]) 用 arbmodule.expand（含重複；最多畫 2 個循環）"""
    e = _AM().expand(cfg, tail=True)
    pts = list(e["points"])
    if e.get("tail"):
        t0, t1, v, _txt = e["tail"]
        pts += [(t0, v), (t1, v)]
    return [x for x, _v in pts], [v for _x, v in pts]


def profile(cfg, cycles=None):
    """實際輸出（給模擬）：(t[], v[])，包含 repeat 次數（最多 20 次）"""
    AM = _AM()
    n = 1 if cfg.continuous else min(max(int(cfg.repeat), 1), 20)
    e = AM.expand(cfg, tail=False, cycles=n if cycles is None else cycles)
    if e["shown"] < n:                                # expand 最多畫 2 個 → 自己接
        pts = AM.expand(cfg, tail=False, cycles=1)["points"]
        cyc = pts[-1][0] - pts[0][0]
        out = []
        for k in range(n):
            out += [(x + k * cyc, v) for x, v in pts]
        return [x for x, _v in out], [v for _x, v in out]
    return [x for x, _v in e["points"]], [v for _x, v in e["points"]]
