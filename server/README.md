# Servidor IA Local – RobotParts Pesados

Servidor FastAPI + SQLite + Ollama para atender la app Android de repuestos de camiones y vehículos pesados en tu red Wi-Fi local.

## 1. Instalación rápida (Windows PowerShell)

```powershell
cd server
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## 2. Iniciar el servidor

```powershell
uvicorn main:app --host 0.0.0.0 --port 8000
```

Al iniciar por primera vez se crea automáticamente `inventory.db` con 18 repuestos de ejemplo para camiones y vehículos pesados (Cummins, Detroit Diesel, Volvo, Mack, Freightliner, Kenworth, Bendix, Meritor, Firestone, Eaton Fuller, Delco Remy, etc.).

## 3. Permitir conexiones desde el teléfono (Firewall de Windows)

Ejecuta PowerShell como **Administrador** una sola vez:

```powershell
New-NetFirewallRule -DisplayName "RobotParts API 8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow
```

Asegúrate de que tu PC y tu teléfono estén en la **misma red Wi-Fi** y escribe en la app Android la IP local de tu PC, por ejemplo:

```text
http://192.168.100.191:8000
```

*(Si pruebas desde el Emulador de Android en la misma PC, usa `http://10.0.2.2:8000`.)*

## 4. Configurar modelo de Ollama (opcional)

El servidor detecta automáticamente **Ollama** en `http://127.0.0.1:11434`. Si quieres elegir un modelo específico:

```powershell
$env:OLLAMA_MODEL="hermes3:latest"
uvicorn main:app --host 0.0.0.0 --port 8000
```

Si Ollama no está corriendo, el servidor sigue respondiendo automáticamente con los datos reales de `inventory.db` (modo respaldo).
