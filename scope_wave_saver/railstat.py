# -*- coding: utf-8 -*-
"""各 rail 時序整理表：Rise time／Fall time／Δt（對參考 rail）＋ 跨次數平均。

2026-12-02 使用者：「再多一個表格整理：各 rail rise/fall time/each rail delta time, mean」
2026-12-02 使用者：「結果有每個 rail voltage mean 值嗎」「要穩定值才抓」→ 加「電壓」：每次擷取 ON 那一端
  「穩定段」的平均（sequencing.steady_mean：±3 % 內、至少 5 % 長、頭尾差 ≤ 1 %；沒穩定 → 空白、不算進平均），
  本次＋跨次數平均／最小／最大（V；電流 rail IBUS 是 A）

每次擷取用 sequencing.analyze 的結果（同一筆波形，PC 計算）：
  · Rise time = 上電那次的 10 % → 90 % 時間；Fall time = 下電那次的 90 % → 10 % 時間（電流 IBUS 用峰值／起始電流的 10–90 %）
  · Δt = 該 rail 上／下電時間（高門檻穿越；RSTn／BUSPG 用邏輯門檻）− 參考 rail（預設 VIN），上電、下電分開
  · 平均 = 這次連續擷取裡所有有值的次數平均；另記最小、最大、次數（CSV）
一次擷取只會是上電或下電其中一種（看 sequencing 的方向判斷），所以 Rise／Fall 各自累計。
"""
from __future__ import annotations

import csv
import math

from .rails import sort_rails

KEYS = ("rise", "fall", "dt_up", "dt_dn")
KEY_TXT = {"rise": "Rise time", "fall": "Fall time", "dt_up": "Δt 上電", "dt_dn": "Δt 下電"}
# 畫面表格欄（ms）
COLS = ("rail", "示波器", "電壓 本次", "電壓 平均", "Rise 本次", "Rise 平均", "Fall 本次", "Fall 平均", "Δt 上電 本次", "Δt 上電 平均",
        "Δt 下電 本次", "Δt 下電 平均", "次數 上／下")
# 畫面表頭（短，1920 寬右欄不用橫捲）：本次值在前、平均在後
HEAD = ("rail", "CH", "V", "平均 V", "Rise", "平均", "Fall", "平均", "Δt 上電", "平均", "Δt 下電", "平均", "次數↑／↓")


def _ok(v):
    return v is not None and isinstance(v, (int, float)) and math.isfinite(v)


def _f(v, nd=3):
    return f"{v * 1e3:.{nd}f}" if _ok(v) else ""


def _fv(v, nd=3):
    return f"{v:.{nd}f}" if _ok(v) else ""


class RailStats:
    """跨次數累計：add(sq_rows, seq) 一次擷取；rows() → 畫面表；save_csv(path)"""

    def __init__(self, ref="VIN"):
        self.ref = ref
        self.data = {}                 # name → {"model","ch","kind","rise":[(seq,v)],"fall":[],"dt_up":[],"dt_dn":[],"last":{}}
        self.order = []
        self.n_up = self.n_dn = 0

    def add(self, sq_rows, seq=None):
        if not sq_rows:
            return
        up = sq_rows[0].get("direction") == "up"
        if up:
            self.n_up += 1
        else:
            self.n_dn += 1
        for x in sort_rails(sq_rows):
            d = self.data.get(x["name"])
            if d is None:
                d = self.data[x["name"]] = {"model": x["model"], "ch": x["ch"], "role": x.get("role", ""), "kind": x["kind"],
                                            "rise": [], "fall": [], "dt_up": [], "dt_dn": [], "v_on": [], "last": {}}
                self.order.append(x["name"])
            tr, dt = x.get("rise"), x.get("delay")
            kt, kd = ("rise", "dt_up") if up else ("fall", "dt_dn")
            d["last"][kt] = tr if _ok(tr) else None
            d["last"][kd] = dt if _ok(dt) else None
            vo = x.get("v_on")
            d["last"]["v_on"] = vo if _ok(vo) else None
            if _ok(vo):
                d["v_on"].append((seq, float(vo)))
            if _ok(tr):
                d[kt].append((seq, float(tr)))
            if _ok(dt) and x["name"] != self.ref:
                d[kd].append((seq, float(dt)))

    @staticmethod
    def stat(vals):
        v = [x for _s, x in vals]
        if not v:
            return {"n": 0, "mean": None, "min": None, "max": None}
        return {"n": len(v), "mean": sum(v) / len(v), "min": min(v), "max": max(v)}

    def names(self):
        return sort_rails([{"name": n, **{k: self.data[n][k] for k in ("model", "ch", "kind")}} for n in self.order])

    def rows(self):
        """→ 畫面表格（字串，單位 ms；參考 rail 的 Δt 標「參考」）"""
        out = []
        for r in self.names():
            n = r["name"]
            d = self.data[n]
            st = {k: self.stat(d[k]) for k in KEYS}
            ref = n == self.ref
            dt = (lambda k: "參考" if ref else _f(d["last"].get(k)))
            dtm = (lambda k: "參考" if ref else _f(st[k]["mean"]))
            sv = self.stat(d.get("v_on", []))
            out.append([n + (" (A)" if d["kind"] == "current" else ""), f"{d['role']} C{d['ch']}",
                        _fv(d["last"].get("v_on")), _fv(sv["mean"]), _f(d["last"].get("rise")), _f(st["rise"]["mean"]), _f(d["last"].get("fall")), _f(st["fall"]["mean"]),
                        dt("dt_up") if d["kind"] != "current" else "", dtm("dt_up") if d["kind"] != "current" else "",
                        dt("dt_dn") if d["kind"] != "current" else "", dtm("dt_dn") if d["kind"] != "current" else "",
                        f"{st['rise']['n']}／{st['fall']['n']}"])
        return out

    def save_csv(self, path):
        """每條 rail 一列：Rise／Fall／Δt 上電／Δt 下電 各自 平均、最小、最大、次數（ms）"""
        head = ["rail", "示波器", "CH", "類型", "電壓 平均 V", "電壓 最小 V", "電壓 最大 V", "電壓 次數"]
        for k in KEYS:
            head += [f"{KEY_TXT[k]} 平均 ms", f"{KEY_TXT[k]} 最小 ms", f"{KEY_TXT[k]} 最大 ms", f"{KEY_TXT[k]} 次數"]
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow([f"# 上電 {self.n_up} 次、下電 {self.n_dn} 次；Rise／Fall = 10 % ↔ 90 %；Δt = 上／下電時間 − 參考 {self.ref}"
                        "（高門檻穿越，RSTn／BUSPG 用邏輯門檻）；時間 = 觸發相對；電流 IBUS 用峰值／起始電流的 10–90 %；"
                        "電壓 = ON 那一端穩定段平均（±3 % 內、至少 5 % 長；沒穩定不抓），IBUS 為 A"])
            w.writerow(head)
            for r in self.names():
                n = r["name"]
                d = self.data[n]
                row = [n, d["model"], f"C{d['ch']}", {"rail": "電源", "logic": "邏輯", "current": "電流"}.get(d["kind"], "")]
                sv = self.stat(d.get("v_on", []))
                row += [_fv(sv["mean"], 4), _fv(sv["min"], 4), _fv(sv["max"], 4), sv["n"]]
                for k in KEYS:
                    if k.startswith("dt") and (n == self.ref or d["kind"] == "current"):
                        row += ["參考" if n == self.ref else "", "", "", ""]
                        continue
                    s = self.stat(d[k])
                    row += [_f(s["mean"], 4), _f(s["min"], 4), _f(s["max"], 4), s["n"]]
                w.writerow(row)
        return path
