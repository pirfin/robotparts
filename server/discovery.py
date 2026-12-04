from __future__ import annotations

import json
import socket
import threading
import time

DISCOVERY_PORT = 8001
DISCOVERY_MAGIC = "ROBOTPARTS_DISCOVER"


def get_local_ipv4_addresses() -> list[str]:
    ips: list[str] = []
    # Preferred outbound IP first
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            primary = s.getsockname()[0]
            if primary and not primary.startswith("127."):
                ips.append(primary)
    except Exception:
        pass

    # All non-loopback IPv4 interfaces (Wi-Fi, Hotspot, Ethernet)
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if (
                ip
                and not ip.startswith("127.")
                and not ip.startswith("169.254.")
                and ip not in ips
            ):
                ips.append(ip)
    except Exception:
        pass

    return ips or ["127.0.0.1"]


class DiscoveryResponder:
    """Listens for UDP discovery pings from Android and broadcasts PC server URL."""

    def __init__(self, api_port: int = 8000) -> None:
        self.api_port = api_port
        self._stop_event = threading.Event()
        self._listen_thread: threading.Thread | None = None
        self._beacon_thread: threading.Thread | None = None

    def _build_payload(self) -> bytes:
        ips = get_local_ipv4_addresses()
        urls = [f"http://{ip}:{self.api_port}" for ip in ips]
        data = {
            "service": "robotparts",
            "store": "RobotParts Pesados",
            "port": self.api_port,
            "urls": urls,
            "primary_url": urls[0],
        }
        return json.dumps(data).encode("utf-8")

    def start(self) -> None:
        if self._listen_thread and self._listen_thread.is_alive():
            return
        self._stop_event.clear()
        self._listen_thread = threading.Thread(target=self._listen_loop, daemon=True)
        self._beacon_thread = threading.Thread(target=self._beacon_loop, daemon=True)
        self._listen_thread.start()
        self._beacon_thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def _listen_loop(self) -> None:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("0.0.0.0", DISCOVERY_PORT))
            sock.settimeout(1.0)
        except Exception as exc:
            print(f"[Discovery] No se pudo abrir UDP {DISCOVERY_PORT}: {exc}")
            return

        with sock:
            while not self._stop_event.is_set():
                try:
                    msg, addr = sock.recvfrom(1024)
                    if DISCOVERY_MAGIC in msg.decode("utf-8", errors="ignore"):
                        sock.sendto(self._build_payload(), addr)
                except socket.timeout:
                    continue
                except Exception:
                    continue

    def _beacon_loop(self) -> None:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        except Exception:
            return

        with sock:
            while not self._stop_event.is_set():
                try:
                    sock.sendto(self._build_payload(), ("255.255.255.255", DISCOVERY_PORT))
                except Exception:
                    pass
                time.sleep(2.5)
