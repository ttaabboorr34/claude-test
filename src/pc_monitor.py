"""
PC-Status-Überwachung via ICMP Ping.
Prüft ob der PC im Netzwerk erreichbar ist.
"""

import subprocess
import platform
import time
from typing import Optional


class PCMonitor:
    def __init__(self, ip: str, ping_timeout: int = 2, ping_count: int = 1):
        self.ip = ip
        self.ping_timeout = ping_timeout
        self.ping_count = ping_count

    def is_online(self) -> bool:
        """Gibt True zurück wenn der PC antwortet."""
        system = platform.system().lower()
        if system == "windows":
            cmd = ["ping", "-n", str(self.ping_count), "-w", str(self.ping_timeout * 1000), self.ip]
        else:
            cmd = ["ping", "-c", str(self.ping_count), "-W", str(self.ping_timeout), self.ip]

        result = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return result.returncode == 0

    def wait_until_online(self, timeout: int = 180, interval: int = 5) -> bool:
        """
        Wartet bis der PC online ist oder das Timeout erreicht wurde.

        Returns:
            True wenn PC online, False wenn Timeout
        """
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.is_online():
                return True
            time.sleep(interval)
        return False

    def wait_until_offline(self, timeout: int = 60, interval: int = 3) -> bool:
        """
        Wartet bis der PC offline ist (nach Shutdown).

        Returns:
            True wenn PC offline, False wenn Timeout
        """
        deadline = time.time() + timeout
        while time.time() < deadline:
            if not self.is_online():
                return True
            time.sleep(interval)
        return False

    def get_status_text(self) -> str:
        return "Online" if self.is_online() else "Offline"
