@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
REM ===========================================================================
REM  NewsAgg / DSH session fix - run ONCE, as ADMINISTRATOR, from a terminal
REM  that lives in your interactive desktop session (RDP or the physical machine).
REM
REM  Why: Chrome needs to create a message-only window, which Windows only
REM  allows in an interactive session (WinSta0). A DSH started from session 0
REM  (SSH / service / another DSH shell) gets window station "Service-0x0-...$"
REM  and every Chrome start dies with "Failed to create a message-only window".
REM
REM  What this does:
REM    1. re-registers the DSH autostart watchdog so it keeps checking every
REM       10 minutes, indefinitely (the previous task lost its repetition).
REM    2. creates "NewsAgg-Publish-2100": runs publish_daily.py at 21:00 in the
REM       user's interactive session, so publishing never depends on DSH's
REM       session again.
REM    3. verifies both tasks and explains how to check them afterwards.
REM
REM  Nothing here touches the ledger, the breaker (beyond the task's own copy
REM  step) or any publish gate.
REM ===========================================================================

set REPO=C:\Users\cyx\Documents\repository_git\NewsAgg
set BASHEXE=C:\Program Files\Git\bin\bash.exe
set AUTOSTART=/c/Users/cyx/.local/bin/autostart-dsh-cyx240.sh

echo === [0/3] 当前终端所在会话 ===
powershell -NoProfile -Command "[System.Diagnostics.Process]::GetCurrentProcess().SessionId"
echo (必须是 1 或更大的交互式会话号；为 0 就换 RDP/物理机终端，别在这里跑)
echo.

echo === [1/3] 重建 DSH 看护任务（登录触发 + 每 10 分钟无限期复查）===
schtasks /Create /TN "dsh-web-autostart-logon" /TR "\"%BASHEXE%\" -lc \"%AUTOSTART%\"" /SC ONLOGON /RU cyx240\cyx /IT /RL HIGHEST /F
schtasks /Create /TN "dsh-web-autostart-tick" /TR "\"%BASHEXE%\" -lc \"%AUTOSTART%\"" /SC MINUTE /MO 10 /RU cyx240\cyx /IT /RL HIGHEST /F
echo.

echo === [2/3] 创建 21:00 发布任务（交互式会话内运行）===
schtasks /Create /TN "NewsAgg-Publish-2100" /TR "\"%REPO%\scripts\publish-task.cmd\"" /SC DAILY /ST 21:00 /RU cyx240\cyx /IT /RL LIMITED /F
echo.

echo === [3/3] 核对 ===
schtasks /Query /TN "dsh-web-autostart-logon" /fo LIST | findstr /i "TaskName Status Next"
schtasks /Query /TN "dsh-web-autostart-tick" /fo LIST | findstr /i "TaskName Status Next"
schtasks /Query /TN "NewsAgg-Publish-2100" /fo LIST | findstr /i "TaskName Status Next"
echo.
echo 完成后可以删掉旧的单任务（如果还在）：
echo   schtasks /Delete /TN "dsh-web-autostart" /F
echo.
echo 提醒：DSH 本体也要重启到交互式会话里，关掉当前实例后在这里跑
echo   "%BASHEXE%" -lc "~/.local/bin/restart-dsh-cyx240.sh"
echo.
pause
endlocal
