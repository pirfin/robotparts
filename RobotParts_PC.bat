@echo off
cd /d "%~dp0"
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe'\" | Where-Object { $_.CommandLine -like '*pc_app.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"

if not exist "%~dp0server\.venv\Scripts\pythonw.exe" (
    echo Configurando RobotParts PC por primera vez...
    python -m venv "%~dp0server\.venv"
    if errorlevel 1 (
        echo ERROR: No se encontro Python. Instala Python 3 desde python.org marcando "Add Python to PATH".
        pause
        exit /b 1
    )
    "%~dp0server\.venv\Scripts\python.exe" -m pip install -r "%~dp0server\requirements.txt"
) else (
    "%~dp0server\.venv\Scripts\python.exe" -c "import pdfplumber, pypdf, xlrd, openpyxl, fastapi" >nul 2>&1
    if errorlevel 1 (
        echo Actualizando librerias de RobotParts PC ^(PDF, Word, Excel^)...
        "%~dp0server\.venv\Scripts\python.exe" -m pip install -r "%~dp0server\requirements.txt"
    )
)

start "" "%~dp0server\.venv\Scripts\pythonw.exe" "%~dp0server\pc_app.py"
