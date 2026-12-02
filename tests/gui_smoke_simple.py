# -*- coding: utf-8 -*-
"""GUI 煙霧測試（需要 DISPLAY；CI 用 xvfb）：簡化版畫面真的有顯示出來（winfo_ismapped ＋ 實際高度）。

    U2_TOOL_DIR=<Autotest_tool> python -m pytest tests/gui_smoke_simple.py
"""
from __future__ import annotations

import os
import tempfile
import unittest

HAVE_DISPLAY = bool(os.environ.get("DISPLAY")) or os.name == "nt"


@unittest.skipUnless(HAVE_DISPLAY, "需要 DISPLAY")
class SimpleGuiTest(unittest.TestCase):
    def setUp(self):
        try:
            from scope_wave_saver.gui import WaveSaverUI
        except SystemExit as e:
            self.skipTest(str(e))
        self.tmp = tempfile.mkdtemp()
        self.st = os.path.join(self.tmp, "settings.json")
        self.app = WaveSaverUI(demo=True, layout="-", settings=self.st)
        self._spin(1.5)

    def tearDown(self):
        try:
            self.app._quit()
        except Exception:  # noqa: BLE001
            pass

    def _spin(self, s):
        import time
        t = time.time()
        while time.time() - t < s:
            self.app.update()
            time.sleep(0.02)

    def _shown(self, w):
        self.app.update_idletasks()
        return bool(w.winfo_ismapped()) and w.winfo_height() > 4

    def test_cards_and_buttons_shown(self):
        a = self.app
        for w in (a.btn_arb, a.btn_go, a.btn_stop, a.cv_arb.get_tk_widget(), a.shot_area, a.saved_txt, a.pb, a.tv_rail):
            self.assertTrue(self._shown(w), w)
        self.assertEqual(sorted(k for k in a.folds if k != "conn"), ["arb", "nvme_cfg", "railt", "saved", "shots", "trig"])
        for k in ("SV3", "SV5", "SV10", "SV11", "SV12", "CUSTOM"):
            self.assertTrue(self._shown(a.arb_tpl_btns[k]), k)
        # 拿掉的東西不在了
        for gone in ("tv_pm", "tv_spec", "fig", "seq_pw"):
            self.assertFalse(hasattr(a, gone), gone)

    def test_ch3_no_voltage_and_manual_ps(self):
        """12-02：CH3 不帶電壓（標籤 CH3）；電源手動預設 0 V，⏻ 輸出 ON → N6705 VOLT／OUTP ON、讀回"""
        a = self.app
        self.assertEqual(a.arb_ch_btns[3].cget("text"), "CH3")
        self.assertEqual(a.v["arb_lb"].get(), "CH3")
        self.assertEqual(a.v["ps_volt"].get(), "0")
        a.v["ps_volt"].set("3.3")
        a.psu_dc(True)
        self._spin(1.0)
        self.assertIn("CH3 3.3 V", a.v_ps_read.get())
        dev = a.psu.dev
        self.assertIn("VOLT 3.3,(@3)", dev.sent)
        self.assertIn("OUTP ON,(@3)", dev.sent)
        a.psu_dc(False)
        self._spin(0.8)
        self.assertIn("OUTP OFF,(@3)", dev.sent)
        a._pick_tpl("CUSTOM")
        self._spin(0.3)
        c = a._custom_get()
        self.assertEqual(c.dc_value, 0.0)
        self.assertEqual(c.params["TRAP"]["v0"], 0.0)

    def test_custom_panel_and_back(self):
        a = self.app
        a._pick_tpl("CUSTOM")
        self._spin(0.5)
        self.assertTrue(self._shown(a.arb_panel))
        self.assertFalse(a.cv_arb.get_tk_widget().winfo_ismapped())
        a.arb_panel.pick_shape("UDEF")
        self._spin(0.5)
        arb = a._arb_cfg()
        self.assertEqual(arb["chans"][0]["tpl"], "CUSTOM")
        self.assertEqual(arb["chans"][0]["ch"], 3)
        a._pick_ch(1)
        self.assertEqual(a.arb_panel.v_ch.get(), "1")
        a._pick_tpl("SV11")
        self._spin(0.4)
        self.assertFalse(a.arb_panel.winfo_ismapped())
        self.assertTrue(self._shown(a.cv_arb.get_tk_widget()))
        self.assertEqual(a.v["trig_slope"].get(), "NEG")

    def test_nvme_fold_no_blank_and_table(self):
        a = self.app
        self.assertFalse(a.nvme_box.winfo_ismapped())         # 預設關：不佔空間
        self.assertIsNone(a.nvme_tab)
        a.v["nvme_on"].set(True)
        a._nvme_toggle()
        self._spin(2.0)
        self.assertTrue(self._shown(a.nvme_box))
        self.assertTrue(self._shown(a.tv_nvme))
        self.assertTrue(self._shown(a.host_chip))
        self.assertEqual(len(a.tv_nvme.get_children()), 1)   # 示範模式立刻 rescan → 1 顆
        a.v["nvme_on"].set(False)
        a._nvme_toggle()
        self._spin(0.3)
        self.assertFalse(a.nvme_box.winfo_ismapped())
        self.assertIsNone(a.nvme_tab)
        self.assertTrue(self._shown(a.host_chip))          # 測試主機燈一直在（OS 自動連線，跟 ④ 勾不勾無關）

    def test_rail_table_after_capture(self):
        """各 rail Rise／Fall／Δt 整理表：擷取後有 12 條 rail、表頭短到不用橫捲"""
        import time
        from scope_wave_saver.gui import set_sim_window
        set_sim_window(-8, 10)
        try:
            a = self.app
            a.v["folder"].set(self.tmp)
            a.start_capture(count=2)
            t = time.time()
            self._spin(1.0)
            while a.cap.running and time.time() - t < 60:
                self._spin(0.2)
            self._spin(0.5)
            rows = [a.tv_rail.item(i, "values") for i in a.tv_rail.get_children()]
            self.assertEqual(len(rows), 12)
            self.assertEqual(rows[0][0], "VIN")
            self.assertEqual(rows[0][6], "參考")
            self.assertTrue(self._shown(a.tv_rail))
            self.assertTrue(os.path.isfile(os.path.join(a.cap.run_dir, "rail_時序整理.csv")))
            # 結束自動匯出 HTML；工具列「📄 匯出 HTML」可按、看得到
            self.assertTrue(os.path.isfile(os.path.join(a.cap.run_dir, "報告.html")))
            self.assertEqual(str(a.btn_html.cget("state")), "normal")
            self.assertTrue(self._shown(a.btn_html))
        finally:
            set_sim_window(-2, 8)

    def test_case_table_select_and_run(self):
        """12-02「這個不是很多個 test case」：case 表一列一個 case，勾選要跑的 → 只跑那些（Test ID 11 勾 1、3）"""
        import csv
        import glob
        import time
        a = self.app
        a._pick_tpl("SV11")
        self._spin(0.6)
        self.assertTrue(self._shown(a.tv_case))
        self.assertEqual(len(a.tv_case.get_children()), 6)
        a._case_all(False)
        for iid in ("0", "2"):
            a._case_off["SV11"].discard(int(iid))
        a._case_fill()
        arb = a._arb_cfg()
        self.assertEqual((arb["nsweep"], arb["cases"]), (2, [0, 2]))
        self.assertIn("勾 2 個", a.v_case_sum.get())
        a.v["folder"].set(self.tmp)
        a.start_arb_capture(loops=1)
        t = time.time()
        self._spin(1.0)
        while a.cap.running and time.time() - t < 90:
            self._spin(0.2)
        with open(glob.glob(os.path.join(a.cap.run_dir, "TestID_結果.csv"))[0], encoding="utf-8-sig") as f:
            rows = [r for r in csv.reader(f)][1:]
        ran = [r[2] for r in rows if r[5] != "未執行"]
        self.assertEqual(ran, ["1", "3"])
        a._case_all(False)
        with self.assertRaises(ValueError):
            a._arb_cfg()

    def test_autosave_roundtrip(self):
        a = self.app
        a._pick_tpl("CUSTOM")
        self._spin(0.3)
        a.arb_panel.pick_shape("STEP")
        a.v["prefix"].set("ROUND")
        a.v["ps_volt"].set("7")
        a.v["arb_lb"].set("VIN 12V")                            # 舊版存的標籤 → 開程式改回 CH3
        a.autosave()
        import json
        d = json.load(open(self.st, encoding="utf-8"))
        self.assertEqual(d["prefix"], "ROUND")
        self.assertFalse(any(k.startswith("nvme_host") or k == "nvme_pw" for k in d))   # 不再有 SSH 主機／密碼
        self.assertEqual(d["arb_custom"]["shape"], "STEP")
        a._quit()
        from scope_wave_saver.gui import WaveSaverUI
        self.app = b = WaveSaverUI(demo=True, layout="-", settings=self.st)
        self._spin(0.8)
        self.assertEqual(b.v["prefix"].get(), "ROUND")
        self.assertEqual(b.v["arb_tpl"].get(), "CUSTOM")
        self.assertEqual(b._custom_get().shape, "STEP")
        self.assertEqual(b.v["ps_volt"].get(), "0")             # 電源手動每次從 0 V 開始
        self.assertEqual(b.v["arb_lb"].get(), "CH3")


if __name__ == "__main__":
    unittest.main()
