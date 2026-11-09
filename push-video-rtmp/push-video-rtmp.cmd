@echo off
setlocal EnableExtensions

rem Publish a video file to an RTMP server: ffmpeg.exe loops the file into
rem rtmp://HOST:PORT/APP/KEY in the background until --stop. Values that come
rem from the caller travel to the child as environment variables (see
rem internal\start-process.ps1), never as command line text - a file named
rem "a & b.mp4" must not be able to inject syntax.

set "TOOL=%~dp0"
set "BIN=%TOOL%internal\bin"
set "RUN=%TOOL%internal\runtime"
set "START=%TOOL%internal\start-process.ps1"
set "FF_PIDFILE=%RUN%\ffmpeg.pid"
set "HOST=110.25.101.53"
set "PORT=1935"
set "APP=live"
set "KEY=stream"
set "FILE="
set "STOP="

:parse
if "%~1"=="" goto :parsed
if /I "%~1"=="-h" goto :usage
if /I "%~1"=="--help" goto :usage
if /I "%~1"=="/?" goto :usage
if /I "%~1"=="--stop" goto :opt_stop
if /I "%~1"=="-H" goto :opt_host
if /I "%~1"=="--host" goto :opt_host
if /I "%~1"=="-p" goto :opt_port
if /I "%~1"=="--port" goto :opt_port
if /I "%~1"=="-a" goto :opt_app
if /I "%~1"=="--app" goto :opt_app
if /I "%~1"=="-k" goto :opt_key
if /I "%~1"=="--key" goto :opt_key
if defined FILE goto :two_files
set "FILE=%~f1"
shift
goto :parse

:opt_stop
set "STOP=1"
shift
goto :parse

:opt_host
if "%~2"=="" goto :host_needs_value
set "HOST=%~2"
shift
shift
goto :parse

:opt_port
if "%~2"=="" goto :port_needs_value
set "PORT=%~2"
shift
shift
goto :parse

:opt_app
if "%~2"=="" goto :app_needs_value
set "APP=%~2"
shift
shift
goto :parse

:opt_key
if "%~2"=="" goto :key_needs_value
set "KEY=%~2"
shift
shift
goto :parse

:host_needs_value
echo [push-video-rtmp] ERROR: -H/--host needs a value
goto :usage_bad

:port_needs_value
echo [push-video-rtmp] ERROR: -p/--port needs a value
goto :usage_bad

:app_needs_value
echo [push-video-rtmp] ERROR: -a/--app needs a value
goto :usage_bad

:key_needs_value
echo [push-video-rtmp] ERROR: -k/--key needs a value
goto :usage_bad

:two_files
echo [push-video-rtmp] ERROR: only one video file may be given
goto :usage_bad

:parsed
set "RTMP_HOST=%HOST%"
powershell -NoProfile -Command "if($env:RTMP_HOST -match '^[A-Za-z0-9_.:-]+$'){ exit 0 } else { exit 1 }"
if errorlevel 1 goto :bad_host
set "RTMP_PORT=%PORT%"
powershell -NoProfile -Command "if($env:RTMP_PORT -match '^[0-9]{1,5}$' -and [int]$env:RTMP_PORT -ge 1 -and [int]$env:RTMP_PORT -le 65535){ exit 0 } else { exit 1 }"
if errorlevel 1 goto :bad_port
set "RTMP_APP=%APP%"
powershell -NoProfile -Command "if($env:RTMP_APP -match '^[A-Za-z0-9_.-]+$'){ exit 0 } else { exit 1 }"
if errorlevel 1 goto :bad_app
set "RTMP_KEY=%KEY%"
powershell -NoProfile -Command "if($env:RTMP_KEY -match '^[A-Za-z0-9_.-]+$'){ exit 0 } else { exit 1 }"
if errorlevel 1 goto :bad_key
if defined STOP goto :stop
if not defined FILE goto :usage_bad
if exist "%FILE%" goto :checked_file
echo [push-video-rtmp] ERROR: not a file: "%FILE%"
exit /b 1

:bad_host
echo [push-video-rtmp] ERROR: invalid host: "%HOST%"
goto :usage_bad

:bad_port
echo [push-video-rtmp] ERROR: invalid port: "%PORT%"
goto :usage_bad

:bad_app
echo [push-video-rtmp] ERROR: invalid RTMP application: "%APP%"
goto :usage_bad

:bad_key
echo [push-video-rtmp] ERROR: invalid stream key: "%KEY%"
goto :usage_bad

:checked_file
call :pidfile_running "%FF_PIDFILE%"
if not errorlevel 1 goto :already_running
del "%FF_PIDFILE%" 2>nul

echo [push-video-rtmp] checking %HOST%:%PORT%
powershell -NoProfile -Command "$c=New-Object System.Net.Sockets.TcpClient; try { $r=$c.BeginConnect($env:RTMP_HOST,[int]$env:RTMP_PORT,$null,$null); if(-not $r.AsyncWaitHandle.WaitOne(5000)){ exit 1 }; $c.EndConnect($r); exit 0 } catch { exit 1 } finally { $c.Close() }"
if errorlevel 1 goto :unreachable

set "FFMPEG=%BIN%\ffmpeg.exe"
if exist "%FFMPEG%" goto :have_ffmpeg
where ffmpeg.exe >nul 2>nul
if errorlevel 1 goto :install_ffmpeg
set "FFMPEG=ffmpeg.exe"
goto :have_ffmpeg

:install_ffmpeg
echo [push-video-rtmp] ffmpeg not found - downloading the static build once
if not exist "%RUN%" mkdir "%RUN%"
set "FF_URL=https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
set "FF_ZIP=%RUN%\ffmpeg.zip"
set "FF_XDIR=%RUN%\ffmpeg-x"
if exist "%FF_ZIP%" del "%FF_ZIP%" 2>nul
if exist "%FF_XDIR%" rmdir /S /Q "%FF_XDIR%" 2>nul
powershell -NoProfile -Command "Invoke-WebRequest -UseBasicParsing -Uri $env:FF_URL -OutFile $env:FF_ZIP"
if errorlevel 1 goto :ff_failed
powershell -NoProfile -ExecutionPolicy Bypass -Command "Expand-Archive -Force -Path $env:FF_ZIP -DestinationPath $env:FF_XDIR"
set "SRC="
for /r "%FF_XDIR%" %%F in (ffmpeg.exe) do if not defined SRC set "SRC=%%F"
if not defined SRC goto :ff_failed
if not exist "%BIN%" mkdir "%BIN%"
copy /Y "%SRC%" "%BIN%\ffmpeg.exe" >nul
if not exist "%BIN%\ffmpeg.exe" goto :ff_failed
del "%FF_ZIP%" 2>nul
rmdir /S /Q "%FF_XDIR%" 2>nul
set "FFMPEG=%BIN%\ffmpeg.exe"
goto :have_ffmpeg

:ff_failed
echo [push-video-rtmp] ERROR: could not obtain ffmpeg - install it and put ffmpeg.exe in "%BIN%"
exit /b 1

:have_ffmpeg
if not exist "%RUN%" mkdir "%RUN%"

echo [push-video-rtmp] publishing "%FILE%" to rtmp://%HOST%:%PORT%/%APP%/%KEY% (loops forever)
call :start_ffmpeg "-c copy"
if not defined FF_PID goto :ffmpeg_start_failed
ping -n 3 127.0.0.1 >nul
call :ffmpeg_alive
if not errorlevel 1 goto :stream_up
echo [push-video-rtmp] stream copy was rejected - retrying with an H.264/AAC transcode
call :start_ffmpeg "-c:v libx264 -preset veryfast -pix_fmt yuv420p -c:a aac"
if not defined FF_PID goto :ffmpeg_start_failed
ping -n 4 127.0.0.1 >nul
call :ffmpeg_alive
if not errorlevel 1 goto :stream_up
echo [push-video-rtmp] ERROR: ffmpeg could not publish "%FILE%" - its log follows
if exist "%RUN%\ffmpeg.log" type "%RUN%\ffmpeg.log"
call :cleanup
exit /b 1

:stream_up
echo(
echo [push-video-rtmp] RTMP publishing
echo(    rtmp://%HOST%:%PORT%/%APP%/%KEY%
echo(    video:  "%FILE%"   (loops forever)
echo(    logs:   "%RUN%\ffmpeg.log"
echo(    stop:   push-video-rtmp.cmd --stop
exit /b 0

:unreachable
echo [push-video-rtmp] ERROR: cannot reach %HOST%:%PORT% - check the server address and that it is up
exit /b 1

:already_running
echo [push-video-rtmp] ERROR: already publishing - run "push-video-rtmp.cmd --stop" first
exit /b 1

:ffmpeg_start_failed
echo [push-video-rtmp] ERROR: could not start ffmpeg
call :cleanup
exit /b 1

:stop
set "STOPPED="
call :kill_pidfile "%FF_PIDFILE%"
if defined STOPPED goto :stopped_some
echo [push-video-rtmp] not running
exit /b 0

:stopped_some
echo [push-video-rtmp] stopped
exit /b 0

:usage
type "%TOOL%internal\usage.md"
exit /b 0

:usage_bad
type "%TOOL%internal\usage.md"
pause
exit /b 2

rem ---------------------------------------------------------------- helpers

:cleanup
call :kill_pidfile "%FF_PIDFILE%"
exit /b 0

:pidfile_running
rem %~1 = pid file; errorlevel 0 when the ffmpeg process in it is alive
set "PF_PID="
if not exist "%~1" exit /b 1
set /p PF_PID=<"%~1"
if not defined PF_PID exit /b 1
set "CHK_PID=%PF_PID%"
call :is_running
exit /b %ERRORLEVEL%

:kill_pidfile
rem %~1 = pid file
set "KF_PID="
if not exist "%~1" exit /b 0
set /p KF_PID=<"%~1"
del "%~1" 2>nul
if not defined KF_PID exit /b 0
set "CHK_PID=%KF_PID%"
call :is_running
if errorlevel 1 exit /b 0
set "KILL_PID=%KF_PID%"
powershell -NoProfile -Command "Stop-Process -Id ([int]$env:KILL_PID) -Force -ErrorAction SilentlyContinue"
set "STOPPED=1"
echo [push-video-rtmp] stopped publisher (pid %KF_PID%)
exit /b 0

:is_running
rem uses CHK_PID; errorlevel 0 when that process is alive and is ffmpeg
if not defined CHK_PID exit /b 1
powershell -NoProfile -Command "$p=Get-Process -Id $env:CHK_PID -ErrorAction SilentlyContinue; if($p -and $p.ProcessName -eq 'ffmpeg'){ exit 0 } else { exit 1 }"
exit /b %ERRORLEVEL%

:ffmpeg_alive
set "CHK_PID=%FF_PID%"
call :is_running
exit /b %ERRORLEVEL%

:start_ffmpeg
rem %~1 = codec arguments
set "FF_EXE=%FFMPEG%"
set "VID_FILE=%FILE%"
set "RTMP_URL=rtmp://%HOST%:%PORT%/%APP%/%KEY%"
set "FF_ARGS=%~1"
set "FF_OUT=%RUN%\ffmpeg.out"
set "FF_ERR=%RUN%\ffmpeg.log"
echo [push-video-rtmp] ffmpeg command (run it yourself to watch the errors live):
echo(    "%FF_EXE%" -nostdin -hide_banner -loglevel warning -re -stream_loop -1 -i "%VID_FILE%" %~1 -f flv "%RTMP_URL%"
set "FF_PID="
for /f "usebackq delims=" %%P in (`powershell -NoProfile -ExecutionPolicy Bypass -File "%START%" -Kind ff 2^>nul`) do set "FF_PID=%%P"
if not defined FF_PID exit /b 0
> "%FF_PIDFILE%" echo(%FF_PID%
exit /b 0
