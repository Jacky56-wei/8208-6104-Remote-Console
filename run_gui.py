# -*- coding: utf-8 -*-
"""PyInstaller / 直接執行的入口：python run_gui.py（等同 python -m scope_wave_saver.gui）

Autotest_tool 路徑自動尋找（要用它的 u2core：theme / ui / pagetpl …），可用 U2_TOOL_DIR 覆寫。
"""
import os
import sys

from scope_wave_saver.tooldir import setup as _tool_setup  # noqa: E402

_tool_setup()   # 自動找 Autotest_tool：U2_TOOL_DIR → 同層 Autotest_tool → C:\SSD_Tool → D:\0.Project…

from scope_wave_saver.gui import main  # noqa: E402

if __name__ == "__main__":
    main()
