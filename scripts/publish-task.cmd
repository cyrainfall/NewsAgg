@echo off
chcp 65001 >nul
REM ---------------------------------------------------------------------------
REM  Non-interactive publish entry used by the Windows scheduled task
REM  "NewsAgg-Publish-2100". Runs in the user's interactive session (session 1),
REM  which is the only place Chrome can create its message-only window.
REM
REM  Log: growth\data\publish-task-<date>.log  (kept 1 file per day)
REM ---------------------------------------------------------------------------
cd /d "C:\Users\cyx\Documents\repository_git\NewsAgg"

set LOG=growth\data\publish-task-%DATE:~0,4%-%DATE:~5,2%-%DATE:~8,2%.log

if exist ".newsagg\breaker.json" (
  echo [%DATE% %TIME%] breaker.json present - keeping a copy, then clearing >> "%LOG%"
  copy /y ".newsagg\breaker.json" "growth\data\breaker-cleared-task-%DATE:~0,4%-%DATE:~5,2%-%DATE:~8,2%.json" >nul
  del /q ".newsagg\breaker.json"
)

echo [%DATE% %TIME%] publish start >> "%LOG%"
python .agents\skills\newsagg-publish\scripts\publish_daily.py --mode publish >> "%LOG%" 2>&1
echo [%DATE% %TIME%] publish exit=%ERRORLEVEL% >> "%LOG%"
