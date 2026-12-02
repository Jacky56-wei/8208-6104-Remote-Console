# -*- coding: utf-8 -*-
"""各 rail Rise／Fall time、Δt（對 VIN）＋ 平均整理表（railstat）。

2026-12-02 使用者：「再多一個表格整理：各 rail rise/fall time/each rail delta time, mean」
用示範波形（lecroy.sim_waves，時間窗 -8～10 ms：上電、下電整段都在畫面內）。
"""
from __future__ import annotations

import csv
import os
import tempfile
import unittest

import numpy as np

from scope_wave_saver import sequencing as SQ
from scope_wave_saver.lecroy import sim_waves
from scope_wave_saver.railstat import COLS, HEAD, RailStats


def _rows(direction, seed):
    rng = np.random.default_rng(seed)
    w = {}
    for m in ("8208HD", "6104B"):
        for ch, tw in sim_waves(m, t0=-8e-3, t1=10e-3, rng=rng, direction=direction).items():
            w[(m, ch)] = tw
    return SQ.analyze(w)


class RailStatTest(unittest.TestCase):
    def test_mean_rise_fall_dt(self):
        rs = RailStats()
        ups = [_rows("up", s) for s in (1, 2, 3)]
        dns = [_rows("down", s) for s in (4, 5)]
        for k, r in enumerate(ups + dns, 1):
            rs.add(r, k)
        self.assertEqual((rs.n_up, rs.n_dn), (3, 2))
        core = rs.data["CORE"]
        rises = [next(x["rise"] for x in r if x["name"] == "CORE") for r in ups]
        self.assertAlmostEqual(rs.stat(core["rise"])["mean"], sum(rises) / 3, places=12)
        self.assertEqual(rs.stat(core["fall"])["n"], 2)
        dts = [next(x["delay"] for x in r if x["name"] == "RSTn") for r in dns]
        self.assertAlmostEqual(rs.stat(rs.data["RSTn"]["dt_dn"])["mean"], sum(dts) / 2, places=12)
        # 上電 RSTn 在 VIN 之後（正）、下電在 VIN 之後掉（負）
        self.assertGreater(rs.stat(rs.data["RSTn"]["dt_up"])["mean"], 0)
        self.assertLess(rs.stat(rs.data["RSTn"]["dt_dn"])["mean"], 0)

    def test_rows_and_csv(self):
        rs = RailStats()
        rs.add(_rows("up", 1), 1)
        rs.add(_rows("down", 2), 2)
        rows = rs.rows()
        self.assertEqual(len(COLS), len(HEAD))
        self.assertEqual([r[0] for r in rows][:4], ["VIN", "VBUS", "IBUS (A)", "BUSPG"])   # 輔機在前
        vin = rows[0]
        self.assertEqual((vin[8], vin[9], vin[10], vin[11]), ("參考", "參考", "參考", "參考"))
        ibus = rows[2]
        self.assertEqual(ibus[8:12], ["", "", "", ""])                                    # 電流沒有 Δt
        self.assertTrue(all(r[5] and r[7] for r in rows))
        self.assertTrue(all(r[2] and r[3] for r in rows))                                  # 每條都有電壓本次、平均                                  # 每條都有 Rise、Fall 平均
        p = os.path.join(tempfile.mkdtemp(), "r.csv")
        rs.save_csv(p)
        with open(p, encoding="utf-8-sig") as f:
            lines = list(csv.reader(f))
        self.assertTrue(lines[0][0].startswith("# 上電 1 次、下電 1 次"))
        self.assertIn("Rise time 平均 ms", lines[1])
        self.assertIn("電壓 平均 V", lines[1])
        self.assertEqual(len(lines), 2 + 12)

    def test_voltage_mean(self):
        """12-02「每個 rail voltage mean 值」：上電取最後 5 %、下電取最前 5 % 的平均；跨次數平均＝各次平均"""
        rs = RailStats()
        ups = [_rows("up", s) for s in (1, 2)]
        dns = [_rows("down", 3)]
        for k, r in enumerate(ups + dns, 1):
            rs.add(r, k)
        vs = [next(x["v_on"] for x in r if x["name"] == "VIN") for r in ups + dns]
        self.assertTrue(all(10.5 < v < 13.5 for v in vs), vs)                     # VIN 12 V
        st = rs.stat(rs.data["VIN"]["v_on"])
        self.assertEqual(st["n"], 3)
        self.assertAlmostEqual(st["mean"], sum(vs) / 3, places=12)
        row = rs.rows()[0]
        self.assertEqual(row[3], f"{sum(vs) / 3:.3f}")
        core = next(x["v_on"] for x in ups[0] if x["name"] == "CORE")
        nom = next(x["nom"] for x in ups[0] if x["name"] == "CORE")
        self.assertAlmostEqual(core, float(nom), delta=0.15 * float(nom))

    def test_starts_high_is_blank_not_zero(self):
        """一開始就在高電位（上電發生在畫面外）→ Rise、Δt 空白，不是 0（12-02 修 _smooth 頭尾補 0 的誤判）"""
        w = {}
        for m in ("8208HD", "6104B"):
            for ch, tw in sim_waves(m, t0=-2e-3, t1=8e-3, rng=np.random.default_rng(1), direction="up").items():
                w[(m, ch)] = tw
        rows = {x["name"]: x for x in SQ.analyze(w)}
        for n in ("VIN", "VBUS", "CORE"):
            self.assertIsNone(rows[n]["t_on"], n)
            self.assertIsNone(rows[n]["delay"], n)


if __name__ == "__main__":
    unittest.main()
