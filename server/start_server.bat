@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Creando entorno virtual...
    python -m venv .venv
)
echo Verificando dependencias...
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
echo.
echo Iniciando servidor RobotParts Pesados en http://0.0.0.0:8000 ...
echo Presiona Ctrl+C para detenerlo.
echo.
".venv\Scripts\python.exe" -m uvicorn main:app --host 0.0.0.0 --port 8000
pause
