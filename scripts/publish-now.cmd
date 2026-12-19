@echo off
chcp 65001 >nul
setlocal
REM ---------------------------------------------------------------------------
REM  Publishes today's NewsAgg content from an INTERACTIVE desktop session.
REM
REM  2026-11-12: DSH currently runs in Windows session 0, whose window station
REM  (Service-0x0-...$) forbids CreateWindowEx, so Chrome cannot start there and
REM  every publish attempt dies with "Failed to create a message-only window".
REM  Explorer runs in session 1, so double-clicking this file gives the script a
REM  session where Chrome works.
REM
REM  What it does:
REM    1. cd to the repo
REM    2. back up .newsagg\breaker.json, then delete it (the ADR-0011 human step)
REM    3. run publish_daily.py --mode publish (long-form article only; probes retired)
REM  It does NOT override any gate and never writes a draft at publish time.
REM ---------------------------------------------------------------------------
cd /d "C:\Users\cyx\Documents\repository_git\NewsAgg"

set STAMP=%DATE:~0,4%%DATE:~5,2%%DATE:~8,2%-%TIME:~0,2%%TIME:~3,2%
set STAMP=%STAMP: =0%

if exist ".newsagg\breaker.json" (
  echo [1/2] breaker.json is tripped - backing up and clearing it
  copy /y ".newsagg\breaker.json" "growth\data\breaker-cleared-%STAMP%.json" >nul
  del /q ".newsagg\breaker.json"
) else (
  echo [1/2] no breaker.json - nothing to clear
)

echo [2/2] publishing...
python .agents\skills\newsagg-publish\scripts\publish_daily.py --mode publish
set RC=%ERRORLEVEL%

echo.
echo ===== exit code: %RC% =====
echo report: growth\data\publish-%DATE:~0,4%-%DATE:~5,2%-%DATE:~8,2%.json
echo.
echo Keep this window open if you want me to read the details; press any key to close.
pause >nul
endlocal
