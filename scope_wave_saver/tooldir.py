# -*- coding: utf-8 -*-
"""找 Autotest_tool（All in Test tool）路徑，讓本工具能 import 它的 u2core。

搜尋順序（第一個含有 u2core 的就用）：
  1. 環境變數 U2_TOOL_DIR
  2. 本 repo 同層的 Autotest_tool（例：C:\\SSD_Tool\\Socpe_PS-Remote-Console → C:\\SSD_Tool\\Autotest_tool）
  3. 同層的 Autotest_tool-main（GitHub 下載 zip 解壓的資料夾名）
  4. C:\\SSD_Tool\\Autotest_tool
  5. D:\\0.Project\\Github_project\\Autotest_tool（原開發機路徑）
  6. exe 所在資料夾同層（PyInstaller 打包後）

找到後會寫回 os.environ["U2_TOOL_DIR"] 並加入 sys.path，arbtpl、gui 等模組就能直接 import u2core。
"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
REPO_DIR = os.path.dirname(_HERE)
_FIXED = (r"C:\SSD_Tool\Autotest_tool", r"D:\0.Project\Github_project\Autotest_tool")


def candidates():
    out = []
    env = os.environ.get("U2_TOOL_DIR")
    if env:
        out.append(env)
    bases = [os.path.dirname(REPO_DIR)]
    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        bases += [os.path.dirname(exe_dir), os.path.dirname(os.path.dirname(exe_dir))]
    for b in bases:
        for name in ("Autotest_tool", "Autotest_tool-main"):
            out.append(os.path.join(b, name))
    out += list(_FIXED)
    seen, uniq = set(), []
    for p in out:
        k = os.path.normcase(os.path.abspath(p))
        if k not in seen:
            seen.add(k)
            uniq.append(p)
    return uniq


def find():
    """回傳第一個含 u2core 的 Autotest_tool 路徑；找不到回 None。"""
    for p in candidates():
        if os.path.isdir(os.path.join(p, "u2core")):
            return os.path.abspath(p)
    return None


def setup():
    """找到就設 U2_TOOL_DIR、加入 sys.path；回傳路徑或 None。"""
    tool = find()
    if tool:
        os.environ["U2_TOOL_DIR"] = tool
        if tool not in sys.path:
            sys.path.insert(0, tool)
    return tool
