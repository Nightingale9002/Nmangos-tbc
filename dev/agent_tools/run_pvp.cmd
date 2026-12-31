@echo off
setlocal
pushd "%~dp0" || exit /b 1
echo Offline combat subset - NOT validated against live combat
pvp_duel.exe pvp-sub.json gurubashi.json 10 42 first.csv > results.jsonl 2> errors.txt
set "status=%errorlevel%"
type results.jsonl
if not "%status%"=="0" type errors.txt
echo See results.jsonl and first.csv in this folder.
popd
if /i not "%~1"=="--quiet" pause
exit /b %status%
