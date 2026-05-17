@echo off
setlocal
set "SCRIPT_DIR=%~dp0"
cd /d "%SCRIPT_DIR%"

where pythonw >nul 2>nul
if %errorlevel%==0 (
    start "" /b pythonw "%SCRIPT_DIR%gpt_image_app.py"
    exit /b
)

where pyw >nul 2>nul
if %errorlevel%==0 (
    start "" /b pyw "%SCRIPT_DIR%gpt_image_app.py"
    exit /b
)

start "" /b python "%SCRIPT_DIR%gpt_image_app.py"
