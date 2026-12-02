@echo off
rem ASCII ONLY in this file: cmd.exe reads .bat files by byte offset, and UTF-8 Chinese text
rem makes it lose its place and run fragments of lines as commands (2026-11-30).
cd /d "%~dp0"
rem Build dist\ScopeWaveSaver\ScopeWaveSaver.exe (target PC needs no Python, but still needs NI-VISA / Keysight IO Libraries).
rem Find Autotest_tool (needs its u2core): U2_TOOL_DIR, sibling Autotest_tool, sibling Autotest_tool-main, C:\SSD_Tool, D:\0.Project...
set "U2_FOUND="
for %%D in ("%U2_TOOL_DIR%" "%~dp0..\Autotest_tool" "%~dp0..\Autotest_tool-main" "C:\SSD_Tool\Autotest_tool" "D:\0.Project\Github_project\Autotest_tool") do (
  if not defined U2_FOUND if not "%%~D"=="" if exist "%%~fD\u2core\" set "U2_FOUND=%%~fD"
)
if not defined U2_FOUND goto :no_u2
set "U2_TOOL_DIR=%U2_FOUND%"
echo [Autotest_tool] %U2_TOOL_DIR%
if exist ".venv\Scripts\python.exe" goto :venv_ok
echo [SETUP] First run: creating .venv and installing packages...
py -3 -m venv .venv || python -m venv .venv
if not exist ".venv\Scripts\python.exe" goto :fail
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :fail
:venv_ok
rem 2026-12-02: paramiko + pyserial (test host auto-connect, w2agent/u2agent); an old .venv gets them here
".venv\Scripts\python.exe" -c "import paramiko, serial" 1>nul 2>nul || ".venv\Scripts\python.exe" -m pip install -r requirements.txt
".venv\Scripts\python.exe" -m pip install pyinstaller
if errorlevel 1 goto :fail
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean ScopeWaveSaver.spec
if errorlevel 1 goto :fail
echo.
echo Done: dist\ScopeWaveSaver\ScopeWaveSaver.exe
pause
exit /b 0

:no_u2
echo [ERROR] Autotest_tool\u2core not found. Looked in:
echo   U2_TOOL_DIR=%U2_TOOL_DIR%
echo   %~dp0..\Autotest_tool
echo   C:\SSD_Tool\Autotest_tool
echo   D:\0.Project\Github_project\Autotest_tool
echo Put Autotest_tool next to this tool's folder, or "set U2_TOOL_DIR=path-of-Autotest_tool" first.
pause
exit /b 1

:fail
echo.
echo [ERROR] Failed. See the messages above.
pause
exit /b 1
