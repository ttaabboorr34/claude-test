"""
USB HID Keyboard Emulation für den Raspberry Pi.

Voraussetzung: Der Pi muss als USB HID Gadget konfiguriert sein (setup.sh ausführen).
Das Gerät /dev/hidg0 muss vorhanden sein.

Protokoll: 8-Byte HID-Report
  Byte 0: Modifier-Tasten (Shift, Ctrl, Alt, Win...)
  Byte 1: Reserviert (immer 0)
  Byte 2-7: Bis zu 6 gleichzeitig gedrückte Tasten (Keycodes)
"""

import struct
import time
from typing import Optional


# ── USB HID Keycodes ──────────────────────────────────────────────────────────

KEYCODE: dict[str, int] = {
    # Buchstaben (a-z)
    "a": 0x04, "b": 0x05, "c": 0x06, "d": 0x07, "e": 0x08, "f": 0x09,
    "g": 0x0A, "h": 0x0B, "i": 0x0C, "j": 0x0D, "k": 0x0E, "l": 0x0F,
    "m": 0x10, "n": 0x11, "o": 0x12, "p": 0x13, "q": 0x14, "r": 0x15,
    "s": 0x16, "t": 0x17, "u": 0x18, "v": 0x19, "w": 0x1A, "x": 0x1B,
    "y": 0x1C, "z": 0x1D,
    # Zahlen
    "1": 0x1E, "2": 0x1F, "3": 0x20, "4": 0x21, "5": 0x22,
    "6": 0x23, "7": 0x24, "8": 0x25, "9": 0x26, "0": 0x27,
    # Sonderzeichen (ohne Shift)
    "\n": 0x28, "\r": 0x28,   # Enter
    "\t": 0x2B,                # Tab
    " ":  0x2C,                # Leertaste
    "-":  0x2D, "_": 0x2D,
    "=":  0x2E, "+": 0x2E,
    "[":  0x2F, "{": 0x2F,
    "]":  0x30, "}": 0x30,
    "\\":  0x31, "|": 0x31,
    ";":  0x33, ":": 0x33,
    "'":  0x34, '"': 0x34,
    "`":  0x35, "~": 0x35,
    ",":  0x36, "<": 0x36,
    ".":  0x37, ">": 0x37,
    "/":  0x38, "?": 0x38,
    # F-Tasten
    "F1": 0x3A, "F2": 0x3B, "F3": 0x3C, "F4": 0x3D,
    "F5": 0x3E, "F6": 0x3F, "F7": 0x40, "F8": 0x41,
    "F9": 0x42, "F10": 0x43, "F11": 0x44, "F12": 0x45,
    # Steuerung
    "ESC": 0x29, "DEL": 0x4C, "BACKSPACE": 0x2A,
    "HOME": 0x4A, "END": 0x4D,
    "PGUP": 0x4B, "PGDN": 0x4E,
    "UP": 0x52, "DOWN": 0x51, "LEFT": 0x50, "RIGHT": 0x4F,
}

# Zeichen die Shift brauchen
SHIFT_CHARS: set[str] = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ!@#$%^&*()_+{}|:\"<>?~")

# Modifier-Bits
MOD_NONE    = 0x00
MOD_LCTRL   = 0x01
MOD_LSHIFT  = 0x02
MOD_LALT    = 0x04
MOD_LSUPER  = 0x08   # Windows-Taste (linke)
MOD_RCTRL   = 0x10
MOD_RSHIFT  = 0x20
MOD_RALT    = 0x40
MOD_RSUPER  = 0x80


# ── HID Keyboard Klasse ───────────────────────────────────────────────────────

class HIDKeyboard:
    """Emuliert eine USB-Tastatur über das Linux USB-Gadget-Interface."""

    NULL_REPORT = struct.pack("8B", 0, 0, 0, 0, 0, 0, 0, 0)

    def __init__(self, device: str = "/dev/hidg0", delay: float = 0.05):
        """
        Args:
            device: Pfad zum HID-Gadget-Gerät
            delay:  Pause zwischen Tastendrücken in Sekunden
        """
        self.device = device
        self.delay = delay

    # ── Internes ──────────────────────────────────────────────────────────────

    def _send_report(self, modifier: int, keycode: int) -> None:
        """Schreibt einen HID-Report (Taste drücken + loslassen)."""
        press   = struct.pack("8B", modifier, 0, keycode, 0, 0, 0, 0, 0)
        release = self.NULL_REPORT
        with open(self.device, "wb") as f:
            f.write(press)
        time.sleep(0.02)
        with open(self.device, "wb") as f:
            f.write(release)
        time.sleep(self.delay)

    # ── Öffentliche API ───────────────────────────────────────────────────────

    def press_key(self, key: str, modifier: int = MOD_NONE) -> None:
        """Drückt eine einzelne Taste (Sondertasten als String, z.B. 'F5', 'ESC')."""
        code = KEYCODE.get(key, 0)
        if code:
            self._send_report(modifier, code)

    def type_char(self, char: str) -> None:
        """Tippt ein einzelnes Zeichen (inkl. automatischem Shift für Großbuchstaben)."""
        modifier = MOD_LSHIFT if char in SHIFT_CHARS else MOD_NONE
        lookup = char.lower() if char in SHIFT_CHARS else char
        code = KEYCODE.get(lookup, 0)
        if code:
            self._send_report(modifier, code)

    def type_text(self, text: str) -> None:
        """Tippt einen kompletten Text zeichenweise."""
        for char in text:
            self.type_char(char)

    def press_enter(self) -> None:
        self._send_report(MOD_NONE, KEYCODE["\n"])

    def press_win_r(self) -> None:
        """Drückt Win+R (Run-Dialog öffnen)."""
        self._send_report(MOD_LSUPER, KEYCODE["r"])
        time.sleep(0.3)

    def press_win_d(self) -> None:
        """Drückt Win+D (Desktop anzeigen)."""
        self._send_report(MOD_LSUPER, KEYCODE["d"])
        time.sleep(0.3)

    def press_ctrl_alt_del(self) -> None:
        """Drückt Ctrl+Alt+Del."""
        report = struct.pack("8B", MOD_LCTRL | MOD_LALT, 0, KEYCODE["DEL"], 0, 0, 0, 0, 0)
        with open(self.device, "wb") as f:
            f.write(report)
        time.sleep(0.02)
        with open(self.device, "wb") as f:
            f.write(self.NULL_REPORT)
        time.sleep(self.delay)

    def open_run_and_type(self, command: str) -> None:
        """Öffnet Win+R, tippt einen Befehl und drückt Enter."""
        self.press_win_r()
        time.sleep(0.5)
        self.type_text(command)
        time.sleep(0.2)
        self.press_enter()
