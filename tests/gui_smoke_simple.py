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
        for w in (a.btn_arb, a.btn_go, a.btn_stop, a.cv_arb.get_tk_widget(), a.wave.cv.get_tk_widget(), a.pb, a.tv_rail):
            self.assertTrue(self._shown(w), w)
        # 12-02：右上預設「〰 波形」（PC 畫、整頁自動縮放），切「📷 實機畫面」看兩台 SCREEN_DUMP
        self.assertFalse(a.shot_area.winfo_ismapped())
        a._pick_view("實機")
        self._spin(0.3)
        self.assertTrue(self._shown(a.shot_area))
        self.assertFalse(a.wave.winfo_ismapped())
        a._pick_view("波形")
        self._spin(0.3)
        self.assertTrue(self._shown(a.wave.cv.get_tk_widget()))
        self.assertEqual(sorted(k for k in a.folds if k != "conn"), ["arb", "nvme_cfg", "railt", "shots", "trig"])
        self.assertFalse(a.saved_txt.winfo_ismapped())       # 12-02：擷取結果不在 UI 顯示
        for k in ("SV3", "SV5", "SV10", "SV11", "SV12", "CUSTOM"):
            self.assertTrue(self._shown(a.arb_tpl_btns[k]), k)
        # 拿掉的東西不在了
        for gone in ("tv_pm", "tv_spec", "fig", "seq_pw"):
            self.assertFalse(hasattr(a, gone), gone)

    def test_ch3_no_voltage_and_manual_ps(self):
        """12-02：CH3 不帶電壓（標籤 CH3）；電源手動預設 0 V，⏻ 輸出 ON → N6705 VOLT／OUTP ON、讀回"""
        a = self.app
        self.assertTrue(a.arb_ch_btns[3].cget("text").startswith("CH3"))
        # 12-02：輸出通道按鈕帶模組型號（示範：SimN6705 SYST:CHAN:MOD?）
        import time
        t = time.time()
        while "N6762A" not in a.arb_ch_btns[3].cget("text") and time.time() - t < 10:
            self._spin(0.2)
        self.assertEqual(a.arb_ch_btns[3].cget("text"), "CH3\nN6762A")
        self.assertEqual(a.arb_ch_btns[1].cget("text"), "CH1\nN6762A")
        self.assertEqual(a._ch_name(3), "CH3 N6762A")
        self.assertTrue(self._shown(a.arb_ch_btns[3]))
        a._set_mods((1, 3), {1: "N6762A", 3: "N6762A"})
        self.assertEqual(a.arb_ch_btns[2].cget("text"), "CH2\n無模組")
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
        # 12-02：認碟後碟機資訊放在 ④ 右邊空白處（型號／序號／韌體／Link…真的有顯示）
        self.assertTrue(self._shown(a.nvme_info))
        txt, stack = [], [a.nvme_info]
        while stack:
            w = stack.pop()
            stack += w.winfo_children()
            if w.winfo_class() == "Label":
                txt.append(w.cget("text"))
        self.assertIn("型號", txt)
        self.assertIn("DEMO SSD 3840GB", txt)
        self.assertTrue(any("Gen5 x4" in t for t in txt), txt)
        a.update_idletasks()
        self.assertGreater(a.nvme_info.winfo_rootx(), a.cb_nvme_auto.winfo_rootx() + 300)   # 在設定列右邊
        # 12-02：作業系統資訊也要 show
        import time
        t = time.time()
        while not getattr(a, "_host_os", None) and time.time() - t < 10:
            self._spin(0.2)
        self._spin(0.3)
        allt = []
        stack = [a.nvme_info]
        while stack:
            w = stack.pop()
            stack += w.winfo_children()
            if isinstance(w, __import__("tkinter").Label) and w.winfo_ismapped():
                allt.append(w.cget("text"))
        self.assertIn("作業系統", allt)
        self.assertIn("Windows 11 Pro 24H2", allt)
        self.assertIn("DEMO SSD 3840GB", allt)
        a.v["nvme_on"].set(False)
        a._nvme_toggle()
        self._spin(0.3)
        self.assertFalse(a.nvme_box.winfo_ismapped())
        self.assertIsNone(a.nvme_tab)
        self.assertTrue(self._shown(a.host_chip))          # 測試主機燈一直在（OS 自動連線，跟 ④ 勾不勾無關）

    def test_case_arb_export_edit_import(self):
        """12-02：每個 test case 的 ARB 可匯出／編輯／匯入；表格標「✎ 已編輯」、按鈕與對話框真的有顯示"""
        import glob
        a = self.app
        a._pick_tpl("SV11")
        self._spin(0.6)
        for w in (a.btn_case_exp, a.btn_case_imp, a.tv_case):
            self.assertTrue(self._shown(w), w)
        d = os.path.join(self.tmp, "arbcsv")
        os.makedirs(d)
        files = a._case_export(folder=d)
        n = len(a.tv_case.get_children())
        self.assertEqual(len(files), n)
        self.assertEqual(sorted(os.path.basename(f) for f in glob.glob(os.path.join(d, "*.csv")))[0], "TestID11_Case01.csv")
        # 改 Case 02 的 CSV：電壓全部 ×0.5 → 匯入只動 Case 02
        from u2core import arbmodule as AM
        T = a._T
        _t, p = a._arb_params()
        c2 = T.build("SV11", p, ch=3, idx=1)
        tt, vv = T.preview(c2)
        c2.shape = "UDEF"
        c2.steps = [[round(v * 0.5, 3), 0.001] for v in vv[::max(1, len(vv) // 50)]]
        f2 = os.path.join(d, "TestID11_Case02.csv")
        AM.export_csv(c2, f2)
        self.assertEqual(a._case_import([f2]), 1)
        vals = a.tv_case.item("1", "values")
        self.assertEqual(vals[5], "✎ 已編輯")
        self.assertEqual(a.tv_case.item("0", "values")[5], "Test ID 定義")
        _t, p = a._arb_params()
        self.assertIn("1", p["override"])
        self.assertIn("1", a._arb_cfg()["chans"][0]["p"]["override"])
        # 雙擊編輯對話框
        w = a._case_edit(0)
        self._spin(0.6)
        self.assertTrue(self._shown(w._panel))
        w._apply()
        self._spin(0.3)
        self.assertEqual(a.tv_case.item("0", "values")[5], "✎ 已編輯")
        # autosave → 重開還在
        a.autosave()
        import json
        with open(self.st, encoding="utf-8") as fh:
            self.assertEqual(sorted(json.load(fh)["case_ovr"]["SV11"]), ["0", "1"])
        a._case_ovr_clear()
        self.assertEqual(a.tv_case.item("1", "values")[5], "Test ID 定義")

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
            self.assertEqual(rows[0][8], "參考")
            self.assertTrue(10.5 < float(rows[0][3]) < 13.5, rows[0])          # 12-02：VIN 電壓平均（V）
            # 12-02：擷取後波形檢視自動填滿（12 條軌）、時間窗自動縮到觀察區（比整段窄）、畫布真的有尺寸
            self.assertEqual(len(a.wave.traces), 12)
            # 12-03：📐 PJ2 設計對照（擷取後是這次的對照圖、圖真的顯示在框裡）
            self.assertTrue(a._design_src and a._design_src.endswith("PJ2設計對照.png"), a._design_src)
            self.assertTrue(os.path.isfile(a._design_src))
            a._pick_view("設計")
            self._spin(0.6)
            self.assertTrue(self._shown(a.design_img))
            self.assertGreater(a._design_tk.width(), 400)
            a._pick_view("波形")
            self._spin(0.3)
            f0, f1 = a.wave.win
            from scope_wave_saver.waveview import full_window
            g0, g1 = full_window(a.wave._waves())
            self.assertLess(f1 - f0, (g1 - g0) * 0.9)
            cw = a.wave.cv.get_tk_widget()
            self.assertGreater(cw.winfo_height(), 200)
            self.assertAlmostEqual(a.wave.fig.get_size_inches()[0] * a.wave.fig.dpi, cw.winfo_width(), delta=4)
            self.assertEqual(a.tv_rail.heading("電壓 平均", "text"), "平均 V")
            # HTML 報告 Rail 表有「電壓 V」欄
            with open(os.path.join(a.cap.run_dir, "報告.html"), encoding="utf-8") as fh:
                self.assertIn("電壓 V", fh.read())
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
        # 12-02 全面檢查：④ 啟用、只勾「認到才跑」沒勾「自動 rescan 判定」→ 認碟關卡照樣要做（以前會整個跳過）
        a.v["nvme_on"].set(True)
        a._nvme_toggle()
        a.v["nvme_auto"].set(False)
        self._spin(1.5)
        cfg = a._nvme_cfg()
        self.assertTrue(cfg["auto"] and cfg["gate"] and cfg["pre"])
        self.assertEqual(cfg["host_os"].get("os"), "Windows 11 Pro 24H2")
        a.start_arb_capture(loops=1)
        t = time.time()
        self._spin(1.0)
        while a.cap.running and time.time() - t < 90:
            self._spin(0.2)
        with open(glob.glob(os.path.join(a.cap.run_dir, "TestID_結果.csv"))[0], encoding="utf-8-sig") as f:
            rows = [r for r in csv.reader(f)][1:]
        ran = [r[2] for r in rows if r[5] != "未執行"]
        self.assertEqual(ran, ["1", "3"])
        self.assertTrue(all(r[6] == "PASS" for r in rows if r[5] != "未執行"), rows)     # 每個 case 都有認碟結果
        self.assertTrue(os.path.isfile(os.path.join(a.cap.run_dir, "nvme_開始前.json")))
        with open(os.path.join(a.cap.run_dir, "報告.html"), encoding="utf-8") as f:
            html = f.read()
        self.assertIn("Windows 11 Pro 24H2", html)                                       # 報告的測試主機有作業系統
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

    def test_os_switch_and_windows_update(self):
        """12-05 使用者：「Scope PS 這個 UI 把雙 OS 設定加進去」「Linux Windows 切換設定」「然後把 Windows 更新也加入」
        → ④ 測試主機 OS 列（下次開機 Linux／Win11、設為預設、切換並重開、Win11 狀態、Windows 更新）真的有顯示；
        自動認碟沒啟用也看得到；Win11 時 Windows 更新視窗打得開、面板與記錄都有高度"""
        a = self.app
        self.assertFalse(a.nvme_box.winfo_ismapped())          # 自動認碟沒啟用
        row = a.os_row
        self.assertIsNotNone(row)
        for w in (row, row.pill, row.onoff, row.switch_btn, row.reload_btn, row.win_btn, a.btn_winupd, row.cur_label):
            self.assertTrue(self._shown(w), w)
        self._spin(2.0)
        self.assertIn("DEMO", a.getvar(str(row.cur_label.cget("textvariable"))))
        self.assertIn("disabled", row.switch_btn.state())          # 示範模式不能切
        self.assertIn("disabled", a.btn_winupd.state())            # 沒連 Win11 不能按
        a.v_status.set("")
        a._win_update_open()                                       # 沒連 Win11 → 擋下、說原因
        self.assertIn("Win11", a.v_status.get())
        self.assertIsNone(getattr(a, "_wu_win", None))

        class H:                                                   # 假的 Win11（w2agent）連線
            hello = {"ver": "1.6"}
            cfg = {"agent_net_host": "10.4.0.1", "agent_net_port": 5555, "agent_token": "t"}
            is_network = True

            def is_windows(self):
                return True

        class L:
            S = None

            def __init__(self):
                self.h = H()

            def current(self):
                return self.h

            def _stale(self, h):
                return False
        a.pclink = L()
        a._win_update_open()
        self._spin(0.6)
        w = a._wu_win
        self.assertIsNotNone(w)
        p = a._wu_panel
        for x in (p, p.relay_btn, p.scan_btn, p.inst_btn, p.tree):
            self.assertTrue(self._shown(x), x)
        logs = [c for c in p.master.winfo_children() if c.winfo_class() == "Text"]
        self.assertTrue(logs and self._shown(logs[0]))
        a._win_update_open()                                       # 再按一次：同一個視窗，不開第二個
        self.assertIs(a._wu_win, w)
        a._wu_close()
        self.assertIsNone(a._wu_win)
        a.pclink = None

    def test_pmeas_on_connect(self):
        """12-05「實圖波形要開 P 一起抓」：一連上兩台就開固定 P（實圖有量測列），背景設定步驟顯示 OK"""
        import time
        a = self.app
        t = time.time()
        while time.time() - t < 10:
            self._spin(0.3)
            sent = {m: list(getattr(a.links[m].dev, "sent", []) or []) for m in a.links}
            if all(any("Measure.P1.ParamEngine" in x for x in v) for v in sent.values()):
                break
        self.assertIn('VBS \'app.Measure.P8.Source1 = "C8"\'', sent["8208HD"])
        self.assertIn('VBS \'app.Measure.P6.ParamEngine = "DeltaTimeAtLevel"\'', sent["6104B"])
        self.assertIn("VBS 'app.Measure.ShowMeasure = True'", sent["6104B"])


if __name__ == "__main__":
    unittest.main()
