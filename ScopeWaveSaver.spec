# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec：python -m PyInstaller --noconfirm --clean ScopeWaveSaver.spec
# u2core 來自 Autotest_tool（不放進本 repo）→ 用 U2_TOOL_DIR 指過去，打包時一併收進 exe
import os
from PyInstaller.utils.hooks import collect_submodules

import sys
sys.path.insert(0, os.path.abspath("."))
from scope_wave_saver.tooldir import find as _find_tool
TOOL = _find_tool() or os.environ.get("U2_TOOL_DIR", "")
if not TOOL or not os.path.isdir(os.path.join(TOOL, "u2core")):
    raise SystemExit(f"找不到 u2core：{TOOL}\\u2core（設 U2_TOOL_DIR=Autotest_tool 路徑）")

# 執行時實際載入的 u2core 模組（其餘 u2core 內的延遲 import 交給 PyInstaller 靜態分析）
U2 = ["u2core", "u2core.alias", "u2core.appdirs", "u2core.autoconn", "u2core.breathbar", "u2core.chartfit",
      "u2core.exporter", "u2core.instruments", "u2core.pagetpl", "u2core.robust", "u2core.scope8208",
      "u2core.scopelabel", "u2core.scopesync", "u2core.shared", "u2core.sshui", "u2core.theme", "u2core.ui",
      "u2core.winfix", "u2core.visapool", "u2core.scopeext", "u2core.scopescale", "u2core.timesync",
      "u2core.arbmodule", "u2core.arbseq", "u2core.arbview",   # 12-02 自訂 ARB 設定頁（ArbPanel／ArbView）
      "u2core.htmlreport", "u2core.reportlayout", "u2core.reporthdr", "u2core.envphoto", "u2core.excelhtml",
      "u2core.casepurpose", "u2core.cfgxl", "u2core.meascmp", "u2core.iomap",   # 12-02 HTML 報告（All in Test 同版面）
      "u2core.pclink", "u2core.shared", "u2core.agenticon", "u2core.osswitch", "u2core.linuxnet", "u2core.logsync",
      "plp5", "plp5.agent", "plp5.hostio", "lrc_win",                            # 12-02 測試主機自動連線（w2agent／u2agent）
      "serial", "serial.tools.list_ports", "serial.urlhandler.protocol_socket",
      "u2core.vinsv", "u2core.resetprofile",
      "u2core.pilltoggle", "u2core.boottime", "u2core.wininspect",               # 12-05 測試主機 Linux／Win11 切換（osswitch.row）
      "win11host", "lrc_scope", "hostcmd", "ssst_theme", "win_update", "win_update_ui"]   # 12-05 Windows 更新（All in Test 同面板）   # 11-29 Test ID 3／5／10／11／12（arbtpl 延遲 import）
hidden = U2 + ["scope_wave_saver.gui", "scope_wave_saver.capture", "scope_wave_saver.sequencing", "scope_wave_saver.link",
               "scope_wave_saver.visa", "scope_wave_saver.lecroy", "scope_wave_saver.arbtpl", "scope_wave_saver.n6705",
               "scope_wave_saver.nvmecheck", "scope_wave_saver.nvmehost",          # 12-02 自動認碟（Linux SSH NVMe rescan）
               "scope_wave_saver.railstat",                                       # 12-02 Rail 時序整理表
               "scope_wave_saver.waveview", "scope_wave_saver.designref",         # 12-02 波形檢視、12-03 PJ2 設計對照
               "u2core.designspec", "u2core.powerprofile", "u2core.plpparams",
               "paramiko", "matplotlib.backends.backend_agg", "matplotlib.backends.backend_tkagg", "PIL.ImageTk",
               "PIL._tkinter_finder", "pyvisa"]
try:
    hidden += collect_submodules("pyvisa_py")
except Exception:  # noqa: BLE001
    pass

a = Analysis(
    ["run_gui.py"],
    pathex=[os.path.abspath("."), TOOL, os.path.join(TOOL, "lrc_win"), os.path.join(TOOL, "lrc_scope")],
    datas=[(os.path.join("scope_wave_saver", "assets"), os.path.join("scope_wave_saver", "assets")),
           (os.path.join(TOOL, "assets", "ssstc_logo_28.png"), "assets"),    # HTML 報告抬頭 logo（u2core.htmlreport._asset）
           (os.path.join(TOOL, "dut_power", "M2_3V3_PowerIC_DesignSpec.json"), "dut_power")],   # 12-03 PJ2 設計對照
    hiddenimports=hidden,
    excludes=["PySide6", "PyQt5", "PyQt6", "scipy", "openpyxl", "pycosmicsdk"],   # 12-02：paramiko 要打包（自動認碟 SSH）
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="ScopeWaveSaver", console=False)
coll = COLLECT(exe, a.binaries, a.datas, name="ScopeWaveSaver")
