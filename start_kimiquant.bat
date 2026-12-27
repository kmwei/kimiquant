@echo off
setlocal EnableExtensions
cd /d "%~dp0"

set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONIOENCODING=utf-8"
if not defined KIMIQUANT_START_WAIT_SECONDS set "KIMIQUANT_START_WAIT_SECONDS=90"
set "LOG_DIR=%~dp0log"
set "START_LOG=%LOG_DIR%\kimiquant_startup.log"

if not exist "%LOG_DIR%" mkdir "%LOG_DIR%" >nul 2>nul
set "WEB_LOG_RUN_ID="
for /f "usebackq delims=" %%T in (`powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-Date -Format 'yyyyMMdd_HHmmss_ffff'"`) do set "WEB_LOG_RUN_ID=%%T"
if not defined WEB_LOG_RUN_ID set "WEB_LOG_RUN_ID=%RANDOM%"
set "WEB_LOG_RUN_ID=%WEB_LOG_RUN_ID%_%RANDOM%"
set "WEB_STDOUT=%LOG_DIR%\kimiquant_web_server.%WEB_LOG_RUN_ID%.stdout.log"
set "WEB_STDERR=%LOG_DIR%\kimiquant_web_server.%WEB_LOG_RUN_ID%.stderr.log"
call :log "start_kimiquant.bat invoked"

set "PYTHON_EXE=python"
if exist "%~dp0.venv\Scripts\python.exe" set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"
set "KIMIQUANT_START_ROOT=%~dp0"
for /f "usebackq delims=" %%P in (`powershell -NoProfile -ExecutionPolicy Bypass -Command "$root=$env:KIMIQUANT_START_ROOT; $files=@((Join-Path $root 'runtime\config\kimiquant_web_config.json'), (Join-Path $root 'kimiquant_web_config.json')); foreach ($f in $files) { if (Test-Path -LiteralPath $f) { try { $c=Get-Content -Raw -LiteralPath $f | ConvertFrom-Json; if ($c.python_executable) { Write-Output ([string]$c.python_executable) }; break } catch {} } }"`) do set "KIMIQUANT_CONFIG_PYTHON=%%P"
if defined KIMIQUANT_CONFIG_PYTHON if exist "%KIMIQUANT_CONFIG_PYTHON%" set "PYTHON_EXE=%KIMIQUANT_CONFIG_PYTHON%"
set "KIMIQUANT_CONFIG_PYTHON="
if not exist "%~dp0kimiquant_web_server.py" (
    echo [ERROR] kimiquant_web_server.py not found in "%~dp0".
    call :log "kimiquant_web_server.py not found"
    call :show_logs
    call :pause_on_error
    endlocal
    exit /b 1
)

"%PYTHON_EXE%" --version >>"%START_LOG%" 2>&1
if errorlevel 1 (
    echo [ERROR] Python is not available. Please install Python or create .venv first.
    echo [ERROR] Tried: %PYTHON_EXE%
    call :log "python unavailable"
    call :show_logs
    call :pause_on_error
    endlocal
    exit /b 1
)

call :ensure_kimiquant_package
if errorlevel 1 (
    echo [ERROR] kimiquant package version check or installation failed.
    call :show_logs
    call :pause_on_error
    endlocal
    exit /b 1
)

set "WEB_PORT=8765"
set "KIMIQUANT_START_ROOT=%~dp0"
for /f "usebackq delims=" %%P in (`powershell -NoProfile -ExecutionPolicy Bypass -Command "$p=8765; $root=$env:KIMIQUANT_START_ROOT; $files=@((Join-Path $root 'runtime\config\kimiquant_web_config.json'), (Join-Path $root 'kimiquant_web_config.json')); foreach ($f in $files) { if (Test-Path -LiteralPath $f) { try { $c=Get-Content -Raw -LiteralPath $f | ConvertFrom-Json; if ($c.web_port) { $p=[int]$c.web_port } elseif ($c.web_server -and $c.web_server.port) { $p=[int]$c.web_server.port }; break } catch {} } }; Write-Output $p"`) do set "WEB_PORT=%%P"
set "KIMIQUANT_START_ROOT="
if not defined WEB_PORT set "WEB_PORT=8765"
if defined KIMIQUANT_WEB_PORT set "WEB_PORT=%KIMIQUANT_WEB_PORT%"
if defined KIMIQUANT_START_WEB_PORT set "WEB_PORT=%KIMIQUANT_START_WEB_PORT%"
set "KIMIQUANT_WEB_PORT=%WEB_PORT%"
if not defined KIMIQUANT_START_REUSE_WAIT_SECONDS set "KIMIQUANT_START_REUSE_WAIT_SECONDS=10"
call :log "web stdout/stderr run logs stdout=%WEB_STDOUT% stderr=%WEB_STDERR%"

if /i "%~1"=="--foreground" goto foreground
if /i "%~1"=="--debug" goto foreground

echo Starting kimiquant web dashboard on port %WEB_PORT%...
echo Logs:
echo   %WEB_STDOUT%
echo   %WEB_STDERR%
echo The web server will start LTtx first, then start PipeHub when the saved mode needs it.
call :log "starting web dashboard port=%WEB_PORT%"

call :is_port_open %WEB_PORT%
if not errorlevel 1 (
    call :wait_for_kimiquant_web %WEB_PORT% %KIMIQUANT_START_REUSE_WAIT_SECONDS%
    if not errorlevel 1 (
        echo kimiquant web dashboard already runs on %WEB_PORT%, reuse it.
        call :log "existing kimiquant web reused port=%WEB_PORT%"
        call :open_browser
        endlocal
        exit /b 0
    )
    echo [ERROR] Port %WEB_PORT% is already used by another process, not kimiquant.
    echo [ERROR] Please stop that process or set KIMIQUANT_WEB_PORT to another port.
    call :log "port occupied by non-kimiquant process port=%WEB_PORT%"
    call :show_port_owner
    call :pause_on_error
    endlocal
    exit /b 1
)

start "kimiquant Web" /min cmd /d /s /c ""%PYTHON_EXE%" "%~dp0kimiquant_web_server.py" --port %WEB_PORT% 1>>"%WEB_STDOUT%" 2>>"%WEB_STDERR%""

call :wait_for_kimiquant_web %WEB_PORT% %KIMIQUANT_START_WAIT_SECONDS%
if errorlevel 1 (
    echo [ERROR] kimiquant web dashboard did not start within %KIMIQUANT_START_WAIT_SECONDS% seconds.
    echo [ERROR] Please check the logs below.
    call :log "web dashboard failed to become ready port=%WEB_PORT%"
    call :show_logs
    call :pause_on_error
    endlocal
    exit /b 1
)

call :open_browser
endlocal
exit /b 0

:open_browser
if not "%KIMIQUANT_START_NO_BROWSER%"=="1" start "" "http://127.0.0.1:%WEB_PORT%/"
echo kimiquant started. Open http://127.0.0.1:%WEB_PORT%/ if the browser did not open.
call :log "start completed port=%WEB_PORT%"
exit /b 0

:foreground
echo Starting kimiquant web dashboard in foreground mode on port %WEB_PORT%...
echo Press Ctrl+C to stop the service.
echo.
call :log "starting foreground web dashboard port=%WEB_PORT%"
"%PYTHON_EXE%" "%~dp0kimiquant_web_server.py" --port %WEB_PORT%
set "WEB_EXIT_CODE=0"
if errorlevel 1 set "WEB_EXIT_CODE=1"
if not "%WEB_EXIT_CODE%"=="0" (
    echo.
    echo [ERROR] kimiquant web dashboard exited with code %WEB_EXIT_CODE%.
    call :log "foreground web dashboard exited code=%WEB_EXIT_CODE%"
    call :show_logs
    call :pause_on_error
)
endlocal & exit /b %WEB_EXIT_CODE%

:ensure_kimiquant_package
echo Comparing installed kimiquant with the project package version...
call :log "checking kimiquant package python=%PYTHON_EXE%"
set "KIMIQUANT_INSTALL_HELPER=%~dp0kimiquant\_editable_install.py"
if not exist "%KIMIQUANT_INSTALL_HELPER%" (
    echo [ERROR] kimiquant install helper was not found: "%KIMIQUANT_INSTALL_HELPER%"
    call :log "kimiquant install helper missing"
    set "KIMIQUANT_INSTALL_HELPER="
    exit /b 1
)
"%PYTHON_EXE%" "%KIMIQUANT_INSTALL_HELPER%" . >>"%START_LOG%" 2>&1
if errorlevel 1 (
    call :log "kimiquant package check or installation failed"
    set "KIMIQUANT_INSTALL_HELPER="
    exit /b 1
)
echo kimiquant package is ready.
call :log "kimiquant package ready"
set "KIMIQUANT_INSTALL_HELPER="
exit /b 0

:is_port_open
set "KIMIQUANT_START_PORT=%~1"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$port=[int]$env:KIMIQUANT_START_PORT; try { $client=[Net.Sockets.TcpClient]::new(); $iar=$client.BeginConnect('127.0.0.1',$port,$null,$null); if ($iar.AsyncWaitHandle.WaitOne(500,$false)) { $client.EndConnect($iar); $client.Close(); exit 0 }; $client.Close(); exit 1 } catch { exit 1 }"
set "PORT_RESULT=0"
if errorlevel 1 set "PORT_RESULT=1"
set "KIMIQUANT_START_PORT="
exit /b %PORT_RESULT%

:wait_for_kimiquant_web
set "KIMIQUANT_START_PORT=%~1"
set "KIMIQUANT_START_WAIT=%~2"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$port=[int]$env:KIMIQUANT_START_PORT; $wait=[int]$env:KIMIQUANT_START_WAIT; $deadline=(Get-Date).AddSeconds($wait); $url='http://127.0.0.1:' + $port + '/api/health'; while ((Get-Date) -lt $deadline) { try { $req=[Net.WebRequest]::Create($url); $req.Method='GET'; $req.Timeout=1000; $req.ReadWriteTimeout=1000; $req.UserAgent='kimiquant-start'; $res=$req.GetResponse(); try { if ([int]$res.StatusCode -eq 200) { $reader=[IO.StreamReader]::new($res.GetResponseStream(), [Text.Encoding]::UTF8); $content=$reader.ReadToEnd(); $reader.Close(); $payload=$content | ConvertFrom-Json; if ($payload.ok -eq $true -and $payload.data.status -eq 'ok') { exit 0 } } } finally { $res.Close() } } catch {}; Start-Sleep -Milliseconds 500 }; exit 1"
set "WAIT_RESULT=0"
if errorlevel 1 set "WAIT_RESULT=1"
set "KIMIQUANT_START_PORT="
set "KIMIQUANT_START_WAIT="
exit /b %WAIT_RESULT%

:show_port_owner
set "KIMIQUANT_START_PORT=%WEB_PORT%"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$port=[int]$env:KIMIQUANT_START_PORT; try { $rows=Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue; foreach ($row in $rows) { $pidValue=$row.OwningProcess; $name='unknown'; try { $name=(Get-Process -Id $pidValue -ErrorAction Stop).ProcessName } catch {}; Write-Output ('Port owner PID={0} Process={1}' -f $pidValue,$name) } } catch {}"
set "KIMIQUANT_START_PORT="
exit /b 0

:show_logs
echo.
echo ===== startup log =====
if exist "%START_LOG%" powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-Content -LiteralPath $env:START_LOG -Tail 40 -ErrorAction SilentlyContinue"
echo.
echo ===== stderr log =====
if exist "%WEB_STDERR%" powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-Content -LiteralPath $env:WEB_STDERR -Tail 80 -ErrorAction SilentlyContinue"
echo.
exit /b 0

:pause_on_error
if "%KIMIQUANT_START_NO_PAUSE%"=="1" exit /b 0
echo.
echo This window stays open because startup failed.
pause
exit /b 0

:log
set "KIMIQUANT_LOG_TS="
for /f "usebackq delims=" %%T in (`powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-Date -Format 'yyyy-MM-ddTHH:mm:ss'"`) do set "KIMIQUANT_LOG_TS=%%T"
if not defined KIMIQUANT_LOG_TS set "KIMIQUANT_LOG_TS=%time%"
>>"%START_LOG%" echo [%KIMIQUANT_LOG_TS%] %~1
set "KIMIQUANT_LOG_TS="
exit /b 0
