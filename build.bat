@echo off
rem 打包成 dist\ScopeWaveSaver\ScopeWaveSaver.exe（目標電腦不需 Python，但仍需 NI-VISA / Keysight IO Libraries）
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
  py -3 -m venv .venv || python -m venv .venv || (pause ^& exit /b 1)
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || (pause ^& exit /b 1)
)
".venv\Scripts\python.exe" -m pip install pyinstaller || (pause ^& exit /b 1)
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean ScopeWaveSaver.spec || (pause ^& exit /b 1)
echo.
echo Done: dist\ScopeWaveSaver\ScopeWaveSaver.exe
pause
