@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ========================================================
echo   INSTALADOR AUTOMATICO - ROBOTPARTS PESADOS (PC)
echo ========================================================
echo.

where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] No se encontro Python 3 en esta PC.
    echo Descargalo de https://www.python.org/downloads/
    echo IMPORTANTE: Marca la casilla "Add Python to PATH" al instalar.
    echo.
    pause
    exit /b 1
)

echo [1/4] Verificando carpetas de datos...
if not exist "%~dp0datos\valery_gdk" mkdir "%~dp0datos\valery_gdk"
if not exist "%~dp0datos\glosario" mkdir "%~dp0datos\glosario"
if not exist "%~dp0datos\proveedores" mkdir "%~dp0datos\proveedores"

echo [2/4] Configurando entorno virtual (.venv)...
if exist "%~dp0server\.venv\Scripts\python.exe" (
    "%~dp0server\.venv\Scripts\python.exe" --version >nul 2>&1
    if errorlevel 1 (
        echo Recreando .venv para esta PC...
        rmdir /s /q "%~dp0server\.venv"
    )
)
if not exist "%~dp0server\.venv\Scripts\python.exe" (
    python -m venv "%~dp0server\.venv"
    if errorlevel 1 (
        echo [ERROR] No se pudo crear el entorno virtual.
        pause
        exit /b 1
    )
)

echo [3/4] Instalando librerias necesarias (FastAPI, Firebird, Excel, Pillow)...
"%~dp0server\.venv\Scripts\python.exe" -m pip install -q -r "%~dp0server\requirements.txt"
if errorlevel 1 (
    echo [ERROR] Fallo la instalacion de librerias. Revisa tu conexion a Internet.
    pause
    exit /b 1
)

echo [4/4] Creando acceso directo "RobotParts Pesados" en el Escritorio...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ws = New-Object -ComObject WScript.Shell; $desk = [Environment]::GetFolderPath('Desktop'); $s = $ws.CreateShortcut((Join-Path $desk 'RobotParts Pesados.lnk')); $s.TargetPath = '%~dp0RobotParts_PC.bat'; $s.WorkingDirectory = '%~dp0'; if (Test-Path '%~dp0server\robotparts_icon.ico') { $s.IconLocation = '%~dp0server\robotparts_icon.ico' }; $s.Save()"

echo.
echo ========================================================
echo   INSTALACION COMPLETA! Abriendo RobotParts Pesados...
echo ========================================================
echo.
call "%~dp0RobotParts_PC.bat"
