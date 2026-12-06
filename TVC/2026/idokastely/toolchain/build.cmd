@echo off
rem Idokastely build: program + CAS files + DSK image.
rem The asset payloads in assets/ are pre-generated (see the project README),
rem so only the assembler step is run here.
setlocal
cd /d "%~dp0.."
where py >nul 2>nul
if not errorlevel 1 (
    py -3.13 "%~dp0build.py" %*
) else (
    python "%~dp0build.py" %*
)
exit /b %errorlevel%
