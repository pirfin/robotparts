from __future__ import annotations

import re
import subprocess
import threading
from pathlib import Path
from typing import Callable

CLOUDFLARED_EXE = Path(__file__).parent / "cloudflared.exe"
URL_REGEX = re.compile(r"https://[a-z0-9\-]+\.trycloudflare\.com")


class QuickTunnel:
    """Starts a free Cloudflare Quick Tunnel pointing to localhost:8000."""

    def __init__(self, port: int = 8000) -> None:
        self.port = port
        self._proc: subprocess.Popen[str] | None = None
        self.public_url: str | None = None

    @property
    def is_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def start(
        self,
        on_url: Callable[[str], None],
        on_error: Callable[[str], None],
    ) -> None:
        if not CLOUDFLARED_EXE.exists():
            on_error("No se encontró server/cloudflared.exe.")
            return
        if self.is_running and self.public_url:
            on_url(self.public_url)
            return

        self.stop()

        def worker() -> None:
            try:
                self._proc = subprocess.Popen(
                    [
                        str(CLOUDFLARED_EXE),
                        "tunnel",
                        "--url",
                        f"http://127.0.0.1:{self.port}",
                        "--protocol",
                        "http2",
                        "--no-autoupdate",
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="ignore",
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                assert self._proc.stdout is not None
                for line in self._proc.stdout:
                    match = URL_REGEX.search(line)
                    if match:
                        self.public_url = match.group(0)
                        on_url(self.public_url)
                        break
                if not self.public_url:
                    on_error("No se pudo obtener el enlace de Internet. Revisa tu conexión.")
            except Exception as exc:
                on_error(f"Error al iniciar el túnel: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    def stop(self) -> None:
        self.public_url = None
        if self._proc and self._proc.poll() is None:
            try:
                self._proc.terminate()
            except Exception:
                pass
        self._proc = None
