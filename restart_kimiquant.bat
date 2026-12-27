@echo off
setlocal EnableExtensions
cd /d "%~dp0"

set "LOG_DIR=%~dp0log"
set "START_LOG=%LOG_DIR%\kimiquant_startup.log"
if not exist "%LOG_DIR%" mkdir "%LOG_DIR%" >nul 2>nul
call :log "restart_kimiquant.bat invoked"

set "WEB_PORT=8765"
set "KIMIQUANT_RESTART_ROOT=%~dp0"
for /f "usebackq delims=" %%P in (`powershell -NoProfile -ExecutionPolicy Bypass -Command "$p=8765; $root=$env:KIMIQUANT_RESTART_ROOT; $files=@((Join-Path $root 'runtime\config\kimiquant_web_config.json'), (Join-Path $root 'kimiquant_web_config.json')); foreach ($f in $files) { if (Test-Path -LiteralPath $f) { try { $c=Get-Content -Raw -LiteralPath $f | ConvertFrom-Json; if ($c.web_port) { $p=[int]$c.web_port } elseif ($c.web_server -and $c.web_server.port) { $p=[int]$c.web_server.port }; break } catch {} } }; Write-Output $p"`) do set "WEB_PORT=%%P"
set "KIMIQUANT_RESTART_ROOT="
if not defined WEB_PORT set "WEB_PORT=8765"
if defined KIMIQUANT_WEB_PORT set "WEB_PORT=%KIMIQUANT_WEB_PORT%"
if defined KIMIQUANT_START_WEB_PORT set "WEB_PORT=%KIMIQUANT_START_WEB_PORT%"

echo Restarting kimiquant local services, keeping LTtx running...
set "KIMIQUANT_STOP_NO_PAUSE=1"
call "%~dp0stop_kimiquant.bat" --keep-lttx
set "STOP_CODE=0"
if errorlevel 1 set "STOP_CODE=1"
if not "%STOP_CODE%"=="0" (
    echo kimiquant stop returned %STOP_CODE%. Will continue only if web port %WEB_PORT% is released.
    call :log "stop returned code=%STOP_CODE%"
)

set "KIMIQUANT_RESTART_WAIT_SECONDS=20"
call :wait_for_port_release %WEB_PORT% %KIMIQUANT_RESTART_WAIT_SECONDS%
set "WAIT_CODE=0"
if errorlevel 1 set "WAIT_CODE=1"
set "KIMIQUANT_RESTART_WAIT_SECONDS="

if not "%WAIT_CODE%"=="0" (
    echo Web port %WEB_PORT% is still listening. Restart aborted to avoid duplicate services.
    call :log "restart aborted because port still listening port=%WEB_PORT%"
    call :pause_on_error
    endlocal
    exit /b 1
)

timeout /t 1 /nobreak >nul
set "KIMIQUANT_RESTART_PREV_START_NO_PAUSE=%KIMIQUANT_START_NO_PAUSE%"
set "KIMIQUANT_START_NO_PAUSE=1"
call "%~dp0start_kimiquant.bat" %*
set "START_CODE=0"
if errorlevel 1 set "START_CODE=1"
if defined KIMIQUANT_RESTART_PREV_START_NO_PAUSE (
    set "KIMIQUANT_START_NO_PAUSE=%KIMIQUANT_RESTART_PREV_START_NO_PAUSE%"
) else (
    set "KIMIQUANT_START_NO_PAUSE="
)
set "KIMIQUANT_RESTART_PREV_START_NO_PAUSE="
if "%START_CODE%"=="0" (
    echo kimiquant restart completed.
    call :log "restart completed port=%WEB_PORT%"
) else (
    echo kimiquant restart failed with code %START_CODE%.
    call :log "restart failed code=%START_CODE%"
    call :pause_on_error
)
endlocal & exit /b %START_CODE%

:wait_for_port_release
set "KIMIQUANT_RESTART_PORT=%~1"
set "KIMIQUANT_RESTART_WAIT=%~2"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$port=[int]$env:KIMIQUANT_RESTART_PORT; $wait=[int]$env:KIMIQUANT_RESTART_WAIT; $deadline=(Get-Date).AddSeconds($wait); while ((Get-Date) -lt $deadline) { try { $client=[Net.Sockets.TcpClient]::new(); $iar=$client.BeginConnect('127.0.0.1',$port,$null,$null); if ($iar.AsyncWaitHandle.WaitOne(500,$false)) { $client.EndConnect($iar); $client.Close() } else { $client.Close(); exit 0 } } catch { exit 0 }; Start-Sleep -Milliseconds 500 }; exit 1"
set "WAIT_RESULT=0"
if errorlevel 1 set "WAIT_RESULT=1"
set "KIMIQUANT_RESTART_PORT="
set "KIMIQUANT_RESTART_WAIT="
exit /b %WAIT_RESULT%

:pause_on_error
if "%KIMIQUANT_RESTART_NO_PAUSE%"=="1" exit /b 0
if "%KIMIQUANT_START_NO_PAUSE%"=="1" exit /b 0
echo.
echo This window stays open because restart failed.
pause
exit /b 0

:log
set "KIMIQUANT_LOG_TS="
for /f "usebackq delims=" %%T in (`powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-Date -Format 'yyyy-MM-ddTHH:mm:ss'"`) do set "KIMIQUANT_LOG_TS=%%T"
if not defined KIMIQUANT_LOG_TS set "KIMIQUANT_LOG_TS=%time%"
>>"%START_LOG%" echo [%KIMIQUANT_LOG_TS%] %~1
set "KIMIQUANT_LOG_TS="
exit /b 0
