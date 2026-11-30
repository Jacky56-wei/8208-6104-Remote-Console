@echo off
rem 執行 ScopeWaveSaver（雙示波器波形工具）。Autotest_tool 路徑自動尋找（可先 set U2_TOOL_DIR 覆寫）
chcp 65001 >nul
cd /d "%~dp0"
rem 自動找 Autotest_tool：U2_TOOL_DIR → 同層 Autotest_tool → 同層 Autotest_tool-main → C:\SSD_Tool → D:\0.Project…
set "U2_FOUND="
for %%D in ("%U2_TOOL_DIR%" "%~dp0..\Autotest_tool" "%~dp0..\Autotest_tool-main" "C:\SSD_Tool\Autotest_tool" "D:\0.Project\Github_project\Autotest_tool") do (
  if not defined U2_FOUND if not "%%~D"=="" if exist "%%~fD\u2core\" set "U2_FOUND=%%~fD"
)
if not defined U2_FOUND (
  echo [錯誤] 找不到 Autotest_tool\u2core，已找過：
  echo   U2_TOOL_DIR=%U2_TOOL_DIR%
  echo   %~dp0..\Autotest_tool
  echo   C:\SSD_Tool\Autotest_tool
  echo   D:\0.Project\Github_project\Autotest_tool
  echo 請把 Autotest_tool 放在本工具同層資料夾，或先 set U2_TOOL_DIR=Autotest_tool 路徑
  pause
  exit /b 1
)
set "U2_TOOL_DIR=%U2_FOUND%"
echo [Autotest_tool] %U2_TOOL_DIR%
if not exist ".venv\Scripts\python.exe" (
  echo [首次執行] 建立 .venv 並安裝套件...
  py -3 -m venv .venv || python -m venv .venv || (pause ^& exit /b 1)
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || (pause ^& exit /b 1)
)
".venv\Scripts\python.exe" -m scope_wave_saver.gui %*
