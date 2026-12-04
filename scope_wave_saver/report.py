# -*- coding: utf-8 -*-
"""HTML 報告：版面跟 All in Test tool 一樣（原樣呼叫 Autotest_tool 共用的 u2core.htmlreport.write_summary，
不改它的格式、不另寫渲染器）。

2026-12-02 使用者：「最後 export html」「Follow all in test report 排版方式」「波形和實圖要放進 HTML，且 ARB CASE 也要有單一張波形」
→ 每次擷取結束自動在 run 資料夾產生 `報告.html`（單一檔），工具列「📄 匯出 HTML」可重產。內容：
  報告表頭（受測裝置 NVMe／陪測儀器 8208HD、6104B、N6705／Linux 測試主機／中控電腦主機板、CPU、記憶體、OS／
  Test ID、時間）→ 數字卡（存波形、主觸發、強制擷取、認盤）→ ARB 與擷取設定 → Test ID 結果表 → Rail 時序整理表
  → 每一次擷取（ARB case）：明細＋兩台實圖＋這個 case 的 ARB 波形＋各通道波形＋原始檔連結。
  （同日先說「每次截取不用秀到 html」，後來改成「波形和實圖要放進 HTML，且 ARB CASE 也要有單一張波形」）
資料全部從 run 資料夾讀：run_info.json、summary.csv、TestID_結果.csv、rail_時序整理.csv、各次 info.json。
"""
from __future__ import annotations

import csv
import datetime as _dt
import glob
import html
import json
import os
import platform
import re
import subprocess
import sys

REPORT_NAME = "報告.html"


# ------------------------------------------------------------------------------------------ 中控電腦資訊
def _run(cmd, timeout=4):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return (r.stdout or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def _read(p):
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def _mem_gb():
    if sys.platform == "win32":
        try:
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MS()
            m.dwLength = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.ullTotalPhys / 2 ** 30
        except Exception:  # noqa: BLE001
            return None
    for ln in _read("/proc/meminfo").splitlines():
        if ln.startswith("MemTotal:"):
            try:
                return int(ln.split()[1]) / 2 ** 20
            except (IndexError, ValueError):
                return None
    return None


def pc_info():
    """中控電腦：主機名稱、主機板、CPU、記憶體、OS（讀不到寫「—」，不猜）"""
    board = cpu = ""
    if sys.platform == "win32":
        ps = ["powershell", "-NoProfile", "-Command"]
        board = _run(ps + ["$b=Get-CimInstance Win32_BaseBoard; \"$($b.Manufacturer) $($b.Product)\""])
        cpu = _run(ps + ["(Get-CimInstance Win32_Processor | Select-Object -First 1).Name"])
    else:
        board = " ".join(x for x in (_read("/sys/class/dmi/id/board_vendor"), _read("/sys/class/dmi/id/board_name")) if x)
        for ln in _read("/proc/cpuinfo").splitlines():
            if ln.lower().startswith("model name"):
                cpu = ln.split(":", 1)[-1].strip()
                break
    mem = _mem_gb()
    return {"主機名稱": platform.node() or "—", "主機板": board or "—", "CPU": cpu or platform.processor() or "—",
            "記憶體": f"{mem:.1f} GB" if mem else "—", "OS": platform.platform() or "—"}


# ------------------------------------------------------------------------------------------ 讀檔
def _table_csv(path):
    if not os.path.isfile(path):
        return None, [], []
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = [r for r in csv.reader(f)]
    note = ""
    if rows and rows[0] and rows[0][0].startswith("#"):
        note = rows[0][0].lstrip("# ").strip()
        rows = rows[1:]
    return note, (rows[0] if rows else []), rows[1:]


def _nvme_dut(caps):
    """受測裝置：最後一次認到碟的 NVMe（型號／序號／韌體／容量／Link）"""
    for js in reversed(caps):
        drv = ((js.get("nvme") or {}).get("drives") or [])
        if drv:
            d = drv[0]
            return [("型號 (mn)", d.get("model") or "—"), ("序號 (sn)", d.get("serial") or "—"), ("韌體 (fr)", d.get("fw") or "—"),
                    ("容量", d.get("capacity") or "—"), ("PCIe Link", d.get("link") or "—"), ("裝置", d.get("dev") or "—")]
    return []


def _header(info, caps, end):
    """All in Test 報告表頭同樣的段落：受測裝置／陪測儀器／Linux 測試主機／中控電腦／測試資訊／測試說明"""
    from u2core import reporthdr as RH
    inst = info.get("instruments") or {}
    scopes = [m for m in inst if m != "N6705"]
    env = [(("示波器" if i == 0 else f"示波器 {i + 1}"), f"{inst[m]}（{'主 MASTER' if i == 0 else '輔 SLAVE'}）")
           for i, m in enumerate(scopes)]
    arb = info.get("arb") or {}
    if "N6705" in inst:
        env.append(("電源供應器", inst["N6705"] + (f"（ARB {arb['channel']}）" if arb.get("channel") else "")))
    demo = bool(info.get("demo"))
    dut = _nvme_dut(caps) or [("受測裝置", "N/A（沒有啟用自動認碟，讀不到 NVMe）")]
    if demo:
        dut = [("來源", "模擬模式（非實機值）")] + dut
    nv = info.get("nvme_host") or {}
    linux = [("測試主機", nv.get("主機") or RH.NA_LINUX)] + ([("帳號", nv.get("帳號"))] if nv.get("帳號") else [])
    from . import nvmehost as NH                     # 12-02：測試主機作業系統（w2agent @sysinfo／u2agent os-release）
    linux += NH.os_rows(nv.get("os"))
    pc = info.get("pc") or {}
    board = [("中控電腦", pc.get("主機名稱", "—")), ("主機板", pc.get("主機板", "—")), ("CPU", pc.get("CPU", "—")),
             ("記憶體", pc.get("記憶體", "—")), ("作業系統 (OS)", pc.get("OS", "—"))]
    tid = info.get("test_id")
    nm = str(arb.get("name", ""))
    nm = nm.split("·", 1)[-1].strip() if tid and nm.startswith("Test ID") else nm
    rows = [(f"Test ID {tid}", nm) if tid else ("Test ID", arb.get("name") or "—（只擷取，沒有跑 ARB）"),
            ("模式", "DEMO 模擬" if demo else "實機"), ("測試開始", info.get("start", "")), ("測試結束", end),
            ("報告產生", _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            ("工具", "ScopeWaveSaver（Dual Scope with Power Supply Remote）")]
    guide = [("目的", "N6705 ARB 改變 DUT VIN，兩台示波器（主 8208HD＋輔 6104B）抓上／下電波形，ARB 後測試主機（w2agent／u2agent）NVMe rescan 確認認盤")]
    return [("受測裝置（DUT）", dut), (RH.ENV_INST, env), (RH.ENV_LINUX, linux), ("中控電腦（主機板／CPU／記憶體／OS）", board),
            ("測試資訊（Test ID / 時間 / 版本）", rows), ("測試說明", guide)]


def _uniq_join(parts):
    """「Case 1」「Case 1 t 10 ms」「t 10 ms」→「Case 1 t 10 ms」（後面的字已被前面包含就不重複）"""
    out = ""
    for p_ in (str(x).strip() for x in parts if x):
        if p_ and p_ not in out:
            out = p_ if (out and out in p_) or not out else f"{out} {p_}"
    return out


def _cases(run_dir, caps, s_rows, col, t_rows):
    """每一次擷取（= 每個 ARB case）一段：判定、明細、實圖（兩台上下）、ARB 波形、各通道波形、原始檔連結。
    2026-12-02 使用者：「波形和實圖要放進 HTML，且 ARB CASE 也要有單一張波形」（取代同日「每次截取不用秀到 html」）"""
    pcr = {r[0]: r[6] for r in t_rows if len(r) > 6}                      # 序號 → PC recognition
    out = []
    for js in caps:
        seq = js.get("seq")
        folder = next((d for d in glob.glob(os.path.join(run_dir, f"{int(seq):04d}_*")) if os.path.isdir(d)), None) \
            if seq is not None else None
        if not folder:
            continue
        pre = f"{int(seq):04d}_"
        row = next((r for r in s_rows if col(r, "序號") == str(seq)), [])
        ch = ((js.get("arb") or {}).get("channels") or [{}])[0]
        nv = js.get("nvme") or {}
        v = pcr.get(str(seq), "")
        if v not in ("PASS", "FAIL"):
            v = ("PASS" if nv.get("result") == "OK" else "FAIL") if nv.get("result") else ""
        case = _uniq_join((f"Case {ch['case']}" if ch.get("case") else "", ch.get("case_label", ""), ch.get("sweep", "")))
        title = f"#{seq}　" + (f"{ch.get('template_name', '')}　{case}" if ch else "只擷取") + \
            (f"　{col(row, '方向')}" if col(row, "方向") else "")
        kvs = [("觸發時間", str(js.get("time", "")).replace("T", " ")), ("觸發方式", col(row, "觸發方式")),
               ("輔觸發", "Y" if js.get("slave_triggered") else "N"), ("方向", col(row, "方向")),
               ("ARB", " ".join(str(x) for x in (f"CH{ch.get('ch')}" if ch.get("ch") else "", ch.get("template_name", ""), case,
                                                f"{ch['duration_s'] * 1e3:.1f} ms" if ch.get("duration_s") else "") if x)),
               ("NVMe", " ".join(str(x) for x in (nv.get("result", ""), f"找到 {nv['found']} 顆" if "found" in nv else "",
                                                 nv.get("link") or "", nv.get("detail") or "") if x)),
               ("備註", js.get("gap_before", "")), ("資料夾", os.path.basename(folder))]
        img = os.path.join(folder, f"{pre}畫面_上下.png")
        extra = [(cap_, os.path.join(folder, f"{pre}{fn}")) for cap_, fn in (("ARB 波形（這個 case）", "ARB波形.png"),
                                                                           ("各通道波形（PC 繪圖）", "波形.png"))
                 if os.path.isfile(os.path.join(folder, f"{pre}{fn}"))]
        links = [(os.path.basename(p_).replace(pre, ""), p_) for p_ in sorted(glob.glob(os.path.join(folder, f"{pre}*.csv")))
                 + sorted(glob.glob(os.path.join(folder, f"{pre}*.trc")))]
        out.append({"title": title, "verdict": v, "kvs": kvs, "image": img if os.path.isfile(img) else None,
                    "caption": f"兩台實圖（輔 6104B 上／主 8208HD 下）· #{seq}", "extra_images": extra, "links": links})
    return out


RAMP_RE = re.compile(r"t1\s*([\d.]+)\s*ms\s*Ramp\s*(up|down)", re.I)


MARGIN_RE = re.compile(r"([\d.]+)\s*%\s*=\s*([\d.]+)\s*V")
PF_STYLE = {True: "background:#DAFBE1;color:#1A7F37", False: "background:#FFEBE9;color:#CF222E"}   # UI 狀態色（PASS／FAIL）
PLP_PG_V = 1.0       # PLP（BUSPG）判定：BUSPG 平均 > 1.0 V = 拉高 = PLP OK（12-04 使用者：「BUSPG OK」；沒量 VSTR）


def _result_html(groups, e, img_src, tname, vin, ch_tbl, unit_head="Test case"):
    """12-04 使用者人工報告（Test ID 10）→「照這樣方式做」→「這些輸出 IO 都會看同樣的」（Test ID 3／5／10／11／12）：
    ① Test Result：一欄一個 test case，列 = VIN 設定（有的話）、各訊號平均、每一次認碟（#1、#2…）、PLP（BUSPG）
    ② Waveform：一格一個 case（主＋輔疊同一張），一列三格
    groups = [(欄名, 圖標題, VIN 設定 or None, [items])]；欄位多時每 8 欄一張表。"""
    from .rails import SIGNAL_ORDER, UNIT_A
    names = [n for n in SIGNAL_ORDER if any(n in it["means"] for g in groups for it in g[3])]
    ntry = max(len(g[3]) for g in groups)

    def avg(its, n):
        vals = [it["means"][n] for it in its if n in it["means"]]
        return sum(vals) / len(vals) if vals else None

    def pf(ok, link=""):
        # 12-04 使用者：「正常要 gen5 4lane」→ 認碟格附上實際 link（Gen5 x4），降速 / 降寬一眼看得到
        lk = f"<br>{e(link)}" if link else ""
        return f"<td style='{PF_STYLE[ok]}'><b>{'Pass' if ok else 'Fail'}</b>{lk}</td>"
    tables = []
    for c0 in range(0, len(groups), 8):
        gs = groups[c0:c0 + 8]
        th = "".join(f"<th>{e(g[0])}</th>" for g in gs)
        rows = []
        if any(g[2] is not None for g in gs):
            rows.append("<tr><td>VIN 設定 (V)</td>" + "".join(f"<td><b>{'—' if g[2] is None else f'{g[2]:g}'}</b></td>"
                                                           for g in gs) + "</tr>")
        for n in names:
            u = "A" if n in UNIT_A else "V"
            cells = ""
            for g in gs:
                a = avg(g[3], n)
                cells += f"<td>{'—' if a is None else (f'{a:.3f}' if u == 'A' else f'{a:.2f}')}</td>"
            rows.append(f"<tr><td>{e(n)} ({u})</td>{cells}</tr>")
        for i in range(ntry):
            cells = ""
            for g in gs:
                its = g[3]
                cells += "<td>—</td>" if i >= len(its) or not its[i]["nv"] else \
                    pf(its[i]["nv"] == "OK", its[i].get("link", ""))
            rows.append(f"<tr><td>NVMe 認碟 #{i + 1}</td>{cells}</tr>")
        cells = ""
        for g in gs:
            a = avg(g[3], "BUSPG")
            cells += "<td>—</td>" if a is None else pf(a > PLP_PG_V)
        rows.append(f"<tr><td>PLP（BUSPG &gt; {PLP_PG_V:g} V）</td>{cells}</tr>")
        tables.append(f"<div class='tw'><table><thead><tr><th>{e(unit_head)}</th>{th}</tr></thead>"
                      f"<tbody>{''.join(rows)}</tbody></table></div>")
    result = ("<h2>Test Result" + (f" · {e(tname)}" if tname else "") + (f"（VIN 標稱 {e(vin)} V）" if vin else "") + "</h2>"
              + "".join(tables) +
              "<p class='note'>電壓 = 每次擷取畫面最後 25 % 的平均（穩定值），多次取平均；PLP 用 BUSPG 是否拉高判定（沒量 VSTR）。</p>")
    figs = []
    for g in groups:
        its = g[3]
        it = next((x for x in its if x["img"]), its[0])
        cap_ = f"#{it['seq']}　{e(it['how'] or '')}" + (f"　認碟 {e(it['nv'])}" if it["nv"] else "")
        body = (f"<figure class='tblimg'><img style='width:100%' src='{img_src(it['img'])}' alt='{e(g[1])}'>"
                f"<figcaption>{cap_}</figcaption></figure>") if it["img"] else f"<div>{cap_}（沒有波形）</div>"
        figs.append(f"<td><b>{e(g[1])}</b>{body}</td>")
    grid = "".join("<tr>" + "".join(figs[i:i + 3]) + "<td></td>" * (3 - len(figs[i:i + 3])) + "</tr>"
                   for i in range(0, len(figs), 3))
    wave = ("<h2>Test Result Waveform（主＋輔同一張）</h2>"
            "<div class='tw'><table><colgroup><col style='width:33.3%'><col style='width:33.3%'><col style='width:33.3%'>"
            f"</colgroup><tbody>{grid}</tbody></table></div>")
    return result + ch_tbl + wave


def _power_seq(run_dir, caps, s_rows, col, info, img_src):
    """2026-12-04 使用者貼人工報告（Power Sequence：左邊 CH／rail 名＋t1 清單，右邊每個 t1 一張 Power On、一張 Power Off）
    →「改為上下圖合在一起」→「這個 UI 內 Test ID report 都改這樣子，因為訊號都量一樣，但 test case 要變動」：
    每個 Test ID 報告都加一段總表：上面是通道對照（兩台示波器量的訊號都一樣），下面每個 test case 一列，
    放那一次的兩台實圖（輔上／主下合成一張 畫面_上下.png）＋觸發方式＋認碟。
      · Test ID 3（Voltage ramp）：每個 t1 一列，Power On（Ramp up）／Power Off（Ramp down）並排（同人工報告）
      · 其他 Test ID（5／10／11／12／自訂 ARB）：每個 case 一列（Case 名稱照該 Test ID 的定義），一欄實圖
    → HTML 片段（write_summary 的 extra_html；不改共用 CSS，只用既有的 table／figure.tblimg）；沒有實圖可放 → ""。"""
    from .rails import NAMES, MASTER_DEF, SLAVE_DEF
    items, vin, tname = [], "", ""
    for js in caps:
        seq = js.get("seq")
        if seq is None:
            continue
        ch = ((js.get("arb") or {}).get("channels") or [{}])[0]
        folder = next((d for d in glob.glob(os.path.join(run_dir, f"{int(seq):04d}_*")) if os.path.isdir(d)), None)
        img = ""                                   # 12-04「波形就要以 master＋slave 一起」→ 合併圖優先，沒有才用兩台實圖
        for fn in ("波形_合併.png", "畫面_上下.png"):
            cand = os.path.join(folder, f"{int(seq):04d}_{fn}") if folder else ""
            if cand and os.path.isfile(cand):
                img = cand
                break
        row = next((r for r in s_rows if col(r, "序號") == str(seq)), [])
        nv = js.get("nvme") or {}
        tname = tname or ch.get("template_name", "")
        if not vin:
            mv = re.search(r"vin=([\d.]+)", col(row, "ARB 參數") or "")
            vin = mv.group(1) if mv else ""
        label = _uniq_join((f"Case {ch['case']}" if ch.get("case") else "", ch.get("case_label", ""), ch.get("sweep", "")))
        items.append({"seq": seq, "case": ch.get("case"), "label": str(ch.get("case_label", "")), "full": label or f"#{seq}",
                      "means": js.get("means") or {},
                      "img": img if img and os.path.isfile(img) else None, "how": col(row, "觸發方式"),
                      "nv": nv.get("result", ""), "link": nv.get("link", "")})
    if not items or not any(it["img"] for it in items):
        return ""
    e = html.escape
    nmax = max(len(NAMES[MASTER_DEF]), len(NAMES[SLAVE_DEF]))     # 通道對照：一台一列（同人工報告左邊的 CH1–CH8 表，橫著放）

    def ch_row(m, role):
        cells = "".join(f"<td>C{i + 1}　<b>{e(n)}</b></td>" for i, n in enumerate(NAMES[m]))
        return f"<tr><td>{role} {m}</td>{cells}{'<td></td>' * (nmax - len(NAMES[m]))}</tr>"
    ch_tbl = ("<div class='tw'><table><thead><tr><th>示波器</th>" + "".join(f"<th>CH{i + 1}</th>" for i in range(nmax))
              + f"</tr></thead><tbody>{ch_row(SLAVE_DEF, '輔')}{ch_row(MASTER_DEF, '主')}</tbody></table></div>")

    def cell(its, label):
        if not its:
            return "<td>—</td>"
        parts = []
        for it in its:
            cap_ = f"#{it['seq']}　{e(it['how'] or '')}" + (f"　認碟 {e(it['nv'])}" if it["nv"] else "")
            if it["img"]:
                parts.append(f"<figure class='tblimg'><img style='width:100%' src='{img_src(it['img'])}' alt='{e(label)} #{it['seq']}'>"
                             f"<figcaption>{cap_}</figcaption></figure>")
            else:
                parts.append(f"<div>{cap_}（沒有實圖）</div>")
        return "<td>" + "".join(parts) + "</td>"

    def nvcell(its):
        txt = "、".join(f"#{it['seq']} {it['nv']}" for it in its if it["nv"])
        bad = any(it["nv"] and it["nv"] != "OK" for it in its)
        return f"<td class='{'fail' if bad else ('pass' if txt else '')}'>{e(txt) or '—'}</td>"

    ramp = {}
    for it in items:
        m = RAMP_RE.search(it["label"])
        if m:
            ramp.setdefault(float(m.group(1)), {"up": [], "down": []})[m.group(2).lower()].append(it)
    head = "Power Sequence" + (f" · {e(tname)}" if tname else "") + (f"（VIN {e(vin)} V）" if vin else "")
    margin = {}
    for it in items:
        mm = MARGIN_RE.search(it["label"])
        if mm:
            margin.setdefault((float(mm.group(1)), float(mm.group(2))), []).append(it)
    if margin and sum(len(v) for v in margin.values()) == len(items):          # Test ID 10：一欄一個 %
        groups = [(f"{p_:g} %", f"VIN = {v_:g} V（{p_:g} %）", v_, margin[(p_, v_)]) for p_, v_ in sorted(margin)]
        return _result_html(groups, e, img_src, tname, vin, ch_tbl, unit_head="Input Voltage Percentage")
    order = {}                                                                   # 其他 Test ID：一欄一個 case
    for it in items:
        order.setdefault((it["case"], it["label"]), []).append(it)
    vset = float(vin) if vin else None
    groups = []
    for (_c, _l), its in order.items():
        lab = its[0]["full"]
        rm = RAMP_RE.search(its[0]["label"])
        groups.append((lab, lab, vset if rm else None, its))
    return _result_html(groups, e, img_src, tname, vin, ch_tbl)


def build(run_dir, out=None, log=None):
    """run 資料夾 → 報告.html（回傳路徑）。版面用 All in Test 共用的 u2core.htmlreport.write_summary（原樣呼叫，不改格式）。
    每一次擷取（ARB case）一段：實圖、ARB 波形、各通道波形（12-02 使用者後來要求放進來）。"""
    from u2core import htmlreport as HR
    out = out or os.path.join(run_dir, REPORT_NAME)
    info = {}
    try:
        with open(os.path.join(run_dir, "run_info.json"), encoding="utf-8") as f:
            info = json.load(f)
    except (OSError, ValueError):
        pass
    _n, s_head, s_rows = _table_csv(os.path.join(run_dir, "summary.csv"))
    _n, t_head, t_rows = _table_csv(os.path.join(run_dir, "TestID_結果.csv"))
    r_note, r_head, r_rows = _table_csv(os.path.join(run_dir, "rail_時序整理.csv"))
    caps = []
    for js in sorted(glob.glob(os.path.join(run_dir, "[0-9][0-9][0-9][0-9]_*", "*_info.json"))):
        try:
            with open(js, encoding="utf-8") as f:
                caps.append(json.load(f))
        except (OSError, ValueError):
            pass
    idx = {h: i for i, h in enumerate(s_head)}

    def col(r, name):
        i = idx.get(name)
        return r[i] if i is not None and i < len(r) else ""
    how = [col(r, "觸發方式") for r in s_rows]
    nv = [col(r, "NVMe 判定") for r in s_rows if col(r, "NVMe 判定")]
    arb = info.get("arb") or {}
    if not info.get("test_id") and caps:
        info["test_id"] = next((j.get("test_id") for j in ((caps[0].get("arb") or {}).get("channels") or []) if j.get("test_id")), None)
    # 總判定：認盤全 OK／PC recognition 全 PASS = PASS；有異常 = FAIL；都沒有（只存波形）= N/A
    pcr = [r[6] for r in t_rows if len(r) > 6 and r[6] in ("PASS", "FAIL")]
    bad = [x for x in nv if x != "OK"] + [x for x in pcr if x == "FAIL"]
    verdict = "FAIL" if bad else ("PASS" if (nv or pcr) else "N/A")
    n_miss, n_force = how.count("未觸發（沒存波形）"), how.count("未觸發 → 強制擷取")
    cards = [("存波形", f"{len(how) - n_miss} 次", ""), ("主觸發", how.count("主觸發"), "pass" if how.count("主觸發") else ""),
             ("未觸發 → 強制擷取", n_force, "warn" if n_force else ""), ("未觸發（沒存波形）", n_miss, "fail" if n_miss else "")]
    if nv:
        cards += [("認盤 OK", nv.count("OK"), "pass"), ("認盤異常", len(nv) - nv.count("OK"), "fail" if len(nv) > nv.count("OK") else "")]
    sections = [("ARB 與擷取設定", [("ARB", arb.get("name", "—（只擷取）")), ("ARB 通道", arb.get("channel", "")),
                                   ("ARB 參數", arb.get("params", "")), ("case 數", arb.get("cases", "")),
                                   ("結束後", arb.get("end", "")), ("主觸發", info.get("trig", "")),
                                   ("時基", info.get("timebase", "")), ("Δt 參考", info.get("ref", "")),
                                   ("資料夾", run_dir)])]
    tables = []
    if t_rows:
        tables.append(("Test ID 結果（TestID_結果.csv）", t_head, t_rows,
                       {"verdict_col": t_head.index("PC recognition") if "PC recognition" in t_head else None, "wrap": {7}}))
    if r_rows:                                       # CSV 有 20 欄 → 報告收成「平均（最小–最大）」一格，不用橫捲
        rh = {h: i for i, h in enumerate(r_head)}

        def cell(r, key):
            g = lambda k: r[rh[k]] if k in rh and rh[k] < len(r) else ""   # noqa: E731
            m = g(f"{key} 平均 ms")
            if m in ("", "參考"):
                return m
            lo, hi = g(f"{key} 最小 ms"), g(f"{key} 最大 ms")
            return f"{m}（{lo}～{hi}）" if lo and hi and lo != hi else m

        def cellv(r):                                # 電壓 V（12-02 使用者：「每個 rail voltage mean 值」）
            g = lambda k: r[rh[k]] if k in rh and rh[k] < len(r) else ""   # noqa: E731
            m, lo, hi = g("電壓 平均 V"), g("電壓 最小 V"), g("電壓 最大 V")
            return f"{m}（{lo}～{hi}）" if m and lo and hi and lo != hi else m
        rail_rows = [[r[0], f"{r[1]} {r[2]}", cellv(r), cell(r, "Rise time"), cell(r, "Fall time"), cell(r, "Δt 上電"), cell(r, "Δt 下電"),
                      f"{r[rh['Rise time 次數']]}／{r[rh['Fall time 次數']]}"] for r in r_rows]
        tables.append(("Rail 時序整理（電壓 V、時間 ms，平均（最小～最大））",
                       ["rail", "示波器 CH", "電壓 V", "Rise time", "Fall time", "Δt 上電", "Δt 下電", "次數 上／下"], rail_rows, {}))
    # 關鍵量測（摘要頁一眼看懂的幾句；不用讓摘要自己從 Rail 表亂抓）
    kp = []
    if nv:
        badseq = [col(r, "序號") for r in s_rows if col(r, "NVMe 判定") not in ("", "OK")]
        kp.append(("FAIL" if badseq else "PASS", "自動認碟",
                   f"{len(nv)} 次 rescan：OK {nv.count('OK')} 次" + (f"，異常 {len(badseq)} 次（序號 {'、'.join(badseq)}）" if badseq else "")))
    if t_rows and pcr:
        kp.append(("FAIL" if "FAIL" in pcr else "PASS", "PC recognition",
                   f"PASS {pcr.count('PASS')}、FAIL {pcr.count('FAIL')}" + (f"、N/A {len(t_rows) - len(pcr)}" if len(t_rows) > len(pcr) else "")))
    kp.append(("", "觸發", f"主觸發 {how.count('主觸發')} 次、強制擷取 {n_force} 次、沒存波形 {n_miss} 次"))
    if r_rows:
        rh = {h: i for i, h in enumerate(r_head)}

        def worst(key, absval=True):
            best = None
            for r in r_rows:
                try:
                    v = float(r[rh[key]])
                except (KeyError, ValueError, IndexError):
                    continue
                if best is None or (abs(v) if absval else v) > (abs(best[1]) if absval else best[1]):
                    best = (r[0], v)
            return best
        parts = []
        for key, lab in (("Rise time 平均 ms", "Rise 最慢"), ("Fall time 平均 ms", "Fall 最慢"),
                         ("Δt 上電 平均 ms", "Δt 上電最大"), ("Δt 下電 平均 ms", "Δt 下電最大")):
            w = worst(key)
            if w:
                parts.append(f"{lab} {w[0]} {w[1]:.3f} ms")
        if parts:
            kp.append(("", "Rail 時序（平均）", "；".join(parts)))
    sp = os.path.join(run_dir, "summary.csv")
    end = _dt.datetime.fromtimestamp(os.path.getmtime(sp)).strftime("%Y-%m-%d %H:%M:%S") if os.path.isfile(sp) else ""
    title = (f"Test ID {info['test_id']} · " if info.get("test_id") else "") + "雙示波器 ＋ N6705 波形擷取"
    cases = _cases(run_dir, caps, s_rows, col, t_rows)
    try:
        pseq = _power_seq(run_dir, caps, s_rows, col, info, HR._data_uri)
    except Exception as e:  # noqa: BLE001
        pseq = ""
        if log:
            log(f"⚠ Power Sequence 總表失敗：{type(e).__name__}: {e}")
    HR.write_summary(out, title, page="Dual Scope ＋ N6705", subtitle=arb.get("name") or "只擷取", verdict=verdict,
                     cards=cards, sections=sections, tables=tables, notes=[r_note] if r_note else [],
                     header=_header(info, caps, end), embed=True, cases=cases, key_points=kp, extra_html=pseq)
    if log:
        log(f"📄 HTML 報告 → {out}")
    return out


def run_info(cap):
    """Capture 開始時的測試資訊 → dict（寫成 run_info.json，報告用）"""
    c = cap.cfg
    inst = {}
    for ln in list(cap.links.values()) + ([cap.psu] if cap.psu is not None else []):
        dev = getattr(ln, "dev", None)
        inst[ln.model] = (getattr(dev, "idn", "") if dev is not None else "") or "（未連線）"
    arb = {}
    a = c.get("arb") or {}
    if a.get("chans"):
        from . import arbtpl as T
        x = a["chans"][0]
        d = T.describe(x["tpl"], x["p"])
        par = {k: v for k, v in d.items() if k not in ("template", "template_name", "test_id", "case", "case_label", "point")}
        arb = {"name": T.TPL_NAME.get(x["tpl"], x["tpl"]), "channel": f"CH{x['ch']} {x.get('label', '')}".strip(),
               "params": "　".join(f"{k}={v}" for k, v in par.items() if v not in ("", None)),
               "cases": a.get("nsweep", 1), "end": "維持最後電壓" if a.get("end") == "keep" else "輸出 OFF"}
    nv = c.get("nvme") or {}
    return {"start": _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "demo": bool(nv.get("sim")) or any(
                getattr(getattr(ln, "dev", None), "sim", False) for ln in cap.links.values()),
            "trig": c.get("trig_text", ""), "timebase": c.get("timebase_text", ""), "ref": c.get("ref", "VIN"),
            "count": c.get("count"), "arb": arb, "instruments": inst, "pc": pc_info(),
            "nvme_host": ({"主機": nv.get("host", ""), "帳號": nv.get("user", ""), "os": dict(nv.get("host_os") or {}),
                           "自動 rescan": "開" if nv.get("auto") else "關", "預期 link": nv.get("expect") or "以第一次 OK 為基準"}
                          if nv.get("on") else None)}
