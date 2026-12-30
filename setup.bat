@echo off
setlocal EnableExtensions
cd /d "%~dp0"

set "NO_PROMPT=0"
if /I "%~1"=="--no-prompt" set "NO_PROMPT=1"

set "WV2_KEY={F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
set "WV2_URL=https://go.microsoft.com/fwlink/p/?LinkId=2124703"
set "PY_URL=https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe"
set "PYTHON_EXE="

echo ========================================================
echo   UPT - Gamer Network Diagnostics Setup (Windows 10/11)
echo ========================================================
echo.

:: ---------------------------------------------------------
:: [1/4] Microsoft Edge WebView2 Runtime (needed on Win 10)
:: ---------------------------------------------------------
echo [1/4] Checking Microsoft Edge WebView2 Runtime...
call :check_webview2
if defined WV2_FOUND (
    echo       OK: Edge WebView2 Runtime is installed.
    goto :step_python
)

echo       Edge WebView2 Runtime not found. Installing...
where winget >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    winget install --id Microsoft.EdgeWebView2Runtime --exact --accept-package-agreements --accept-source-agreements
    call :check_webview2
    if defined WV2_FOUND (
        echo       OK: Edge WebView2 Runtime installed via winget.
        goto :step_python
    )
)

echo       Falling back to Microsoft Evergreen Bootstrapper...
set "WV2_INSTALLER=%TEMP%\MicrosoftEdgeWebview2Setup.exe"
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { Invoke-WebRequest -Uri '%WV2_URL%' -OutFile '%WV2_INSTALLER%' -UseBasicParsing } catch { exit 1 }"
if %ERRORLEVEL% NEQ 0 (
    echo ERROR: Failed to download Edge WebView2 Runtime installer.
    goto :fail
)
"%WV2_INSTALLER%" /silent /install
del /f /q "%WV2_INSTALLER%" >nul 2>&1
call :check_webview2
if not defined WV2_FOUND (
    echo ERROR: Edge WebView2 Runtime installation could not be verified.
    echo        Please install it manually from https://developer.microsoft.com/microsoft-edge/webview2/
    goto :fail
)
echo       OK: Edge WebView2 Runtime installed.

:: ---------------------------------------------------------
:: [2/4] Python 3.10+ (64-bit)
:: ---------------------------------------------------------
:step_python
echo.
echo [2/4] Checking Python 3.10+ ^(64-bit^)...
call :find_python
if defined PYTHON_EXE (
    echo       OK: Found Python at "%PYTHON_EXE%"
    goto :step_venv
)

echo       Compatible 64-bit Python not found. Installing Python 3.12...
where winget >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    winget install --id Python.Python.3.12 --exact --accept-package-agreements --accept-source-agreements
    call :find_python
    if defined PYTHON_EXE (
        echo       OK: Installed Python at "%PYTHON_EXE%"
        goto :step_venv
    )
)

echo       Falling back to official Python 3.12.10 x64 installer...
set "PY_INSTALLER=%TEMP%\python-3.12.10-amd64.exe"
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { Invoke-WebRequest -Uri '%PY_URL%' -OutFile '%PY_INSTALLER%' -UseBasicParsing } catch { exit 1 }"
if %ERRORLEVEL% NEQ 0 (
    echo ERROR: Failed to download Python 3.12 installer.
    goto :fail
)
"%PY_INSTALLER%" /passive InstallAllUsers=0 PrependPath=1 Include_test=0
del /f /q "%PY_INSTALLER%" >nul 2>&1
call :find_python
if not defined PYTHON_EXE (
    echo ERROR: Could not locate 64-bit Python 3.10+ after installation.
    echo        Please close this window, reopen it, and run setup.bat again.
    goto :fail
)
echo       OK: Installed Python at "%PYTHON_EXE%"

:: ---------------------------------------------------------
:: [3/4] Virtual Environment & Dependencies
:: ---------------------------------------------------------
:step_venv
echo.
echo [3/4] Setting up virtual environment ^(.venv^)...
if not exist ".venv\Scripts\python.exe" (
    "%PYTHON_EXE%" -m venv .venv
    if %ERRORLEVEL% NEQ 0 (
        echo ERROR: Failed to create .venv virtual environment.
        goto :fail
    )
) else (
    echo       Existing .venv detected.
)

".venv\Scripts\python.exe" -m pip install --upgrade pip setuptools wheel
if %ERRORLEVEL% NEQ 0 (
    echo ERROR: Failed to upgrade pip/setuptools/wheel.
    goto :fail
)

".venv\Scripts\python.exe" -m pip install -r requirements.txt
if %ERRORLEVEL% NEQ 0 (
    echo ERROR: Failed to install dependencies from requirements.txt.
    goto :fail
)

:: ---------------------------------------------------------
:: [4/4] Verify Installation
:: ---------------------------------------------------------
echo.
echo [4/4] Verifying installation...
".venv\Scripts\python.exe" -c "import webview, httpx; print('UPT dependencies verified successfully.')"
if %ERRORLEVEL% NEQ 0 (
    echo ERROR: Dependency verification failed.
    goto :fail
)

echo.
echo ========================================================
echo   Setup complete! Run launch.vbs to start UPT silently.
echo ========================================================

if "%NO_PROMPT%"=="1" exit /b 0

echo.
choice /c YN /n /m "Launch UPT now? [Y/N] "
if %ERRORLEVEL% EQU 1 (
    wscript "%~dp0launch.vbs"
)
exit /b 0

:: ---------------------------------------------------------
:: Helpers
:: ---------------------------------------------------------
:check_webview2
set "WV2_FOUND="
reg query "HKLM\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\%WV2_KEY%" /v pv >nul 2>&1
if %ERRORLEVEL% EQU 0 set "WV2_FOUND=1" & exit /b 0
reg query "HKLM\SOFTWARE\Microsoft\EdgeUpdate\Clients\%WV2_KEY%" /v pv >nul 2>&1
if %ERRORLEVEL% EQU 0 set "WV2_FOUND=1" & exit /b 0
reg query "HKCU\SOFTWARE\Microsoft\EdgeUpdate\Clients\%WV2_KEY%" /v pv >nul 2>&1
if %ERRORLEVEL% EQU 0 set "WV2_FOUND=1" & exit /b 0
exit /b 0

:find_python
set "PYTHON_EXE="
for %%P in (
    "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    "C:\Program Files\Python312\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
    "C:\Program Files\Python313\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
    "C:\Program Files\Python311\python.exe"
    "%LOCALAPPDATA%\Programs\Python\Python310\python.exe"
    "C:\Program Files\Python310\python.exe"
) do (
    if exist %%~P (
        call :probe_python %%P
        if defined PYTHON_EXE exit /b 0
    )
)
where py >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    call :probe_python_cmd "py -3.12"
    if defined PYTHON_EXE exit /b 0
    call :probe_python_cmd "py -3"
    if defined PYTHON_EXE exit /b 0
)
where python >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    call :probe_python_cmd "python"
    if defined PYTHON_EXE exit /b 0
)
exit /b 0

:probe_python
set "CAND=%~1"
"%CAND%" -c "import sys, struct; sys.exit(0 if sys.version_info >= (3, 10) and struct.calcsize('P') == 8 else 1)" >nul 2>&1
if %ERRORLEVEL% EQU 0 set "PYTHON_EXE=%CAND%"
exit /b 0

:probe_python_cmd
set "CMD_STR=%~1"
%CMD_STR% -c "import sys, struct; sys.exit(0 if sys.version_info >= (3, 10) and struct.calcsize('P') == 8 else 1)" >nul 2>&1
if %ERRORLEVEL% NEQ 0 exit /b 0
for /f "usebackq delims=" %%E in (`%CMD_STR% -c "import sys; print(sys.executable)" 2^>nul`) do (
    set "PYTHON_EXE=%%E"
)
exit /b 0

:fail
echo.
if "%NO_PROMPT%"=="0" pause
exit /b 1
