"""
Wake-on-LAN: Sendet ein Magic Packet um den PC zu starten.
Voraussetzung: WoL muss im BIOS des PCs aktiviert sein.
"""

import socket
import struct


def send_wol(mac_address: str, broadcast: str = "255.255.255.255", port: int = 9) -> None:
    """
    Sendet ein Wake-on-LAN Magic Packet an die angegebene MAC-Adresse.

    Args:
        mac_address: MAC-Adresse des PCs (z.B. "AA:BB:CC:DD:EE:FF")
        broadcast:   Broadcast-Adresse des Netzwerks
        port:        UDP-Port (Standard: 9)
    """
    mac_clean = mac_address.replace(":", "").replace("-", "")
    if len(mac_clean) != 12:
        raise ValueError(f"Ungültige MAC-Adresse: {mac_address}")

    mac_bytes = bytes.fromhex(mac_clean)
    magic_packet = b"\xff" * 6 + mac_bytes * 16

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.connect((broadcast, port))
        sock.send(magic_packet)

    print(f"[WoL] Magic Packet gesendet an {mac_address} über {broadcast}:{port}")
