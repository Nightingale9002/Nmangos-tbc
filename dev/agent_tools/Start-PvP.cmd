@echo off
setlocal
if /i not "%COMPUTERNAME%"=="Z7-RA5" exit /b 1
cd /d "%~dp0PvP-LocalBuild" || exit /b 1
echo Starting the PvP build queue. Close this window to stop.
echo [%DATE% %TIME%] Building the queue receiver >>start.log
set "CSC=%SystemRoot%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
"%CSC%" /nologo /platform:x64 /out:PvPBuild.exe PvPBuild.cs >>start.log 2>&1
if errorlevel 1 goto :failed
echo [%DATE% %TIME%] Starting the queue receiver >>start.log
.\PvPBuild.exe 2>>start.log
if not errorlevel 1 exit /b 0
:failed
echo [%DATE% %TIME%] Startup failed, code %ERRORLEVEL% >>start.log
type start.log
pause
exit /b 1
