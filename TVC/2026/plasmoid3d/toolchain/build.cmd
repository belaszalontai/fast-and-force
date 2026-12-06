@echo off
rem TVC toolchain build wrapper.
rem Runs build.py with Python 3.13 (portable Python on this machine).
setlocal
cd /d "%~dp0.."
where py >nul 2>nul
if not errorlevel 1 (
    py -3.13 "%~dp0build.py" %*
) else (
    python "%~dp0build.py" %*
)
exit /b %errorlevel%
