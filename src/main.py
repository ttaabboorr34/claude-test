"""
Raspberry Pi PC Controller – Flask API

Endpunkte:
  POST /start-pc       → WoL senden, Login + Claude öffnen
  POST /shutdown-pc    → PC herunterfahren
  POST /ask-claude     → Anfrage an Claude API senden
  GET  /status         → Aktuellen Status abfragen
  POST /reset-chat     → Gesprächsverlauf zurücksetzen
"""

import json
import os
import threading
import time
import logging

from flask import Flask, request, jsonify

from wol import send_wol
from pc_monitor import PCMonitor
from hid_keyboard import HIDKeyboard
from claude_client import ClaudeClient

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger(__name__)

# ── Konfiguration laden ───────────────────────────────────────────────────────
CONFIG_PATH = os.path.join(os.path.dirname(__file__), "..", "config.json")

with open(CONFIG_PATH) as f:
    config = json.load(f)

# ── Komponenten initialisieren ────────────────────────────────────────────────
monitor  = PCMonitor(config["pc_ip"])
keyboard = HIDKeyboard(device=config.get("hid_device", "/dev/hidg0"))
claude   = ClaudeClient(
    api_key=config["claude_api_key"],
    model=config.get("claude_model", "claude-sonnet-4-6"),
)

# Shared state (thread-safe via GIL für einfache dict-Zugriffe)
state = {
    "status": "offline",      # offline | starting | logging_in | opening_claude | ready | error
    "claude_open": False,
    "last_error": "",
}

app = Flask(__name__)


# ── Hintergrund-Thread: Startup-Sequenz ───────────────────────────────────────

def pc_startup_sequence() -> None:
    """Wartet auf den PC, loggt ein und öffnet Claude im Browser."""
    try:
        state["status"] = "starting"
        log.info("Warte auf PC (%s)...", config["pc_ip"])

        online = monitor.wait_until_online(
            timeout=config.get("startup_wait_timeout", 180),
            interval=5,
        )
        if not online:
            state["status"] = "error"
            state["last_error"] = "PC hat nicht innerhalb von 3 Minuten geantwortet."
            log.error(state["last_error"])
            return

        log.info("PC ist online. Warte %ds damit der Login-Bildschirm lädt...",
                 config.get("login_settle_time", 15))
        state["status"] = "logging_in"
        time.sleep(config.get("login_settle_time", 15))

        # Passwort eingeben + Enter
        log.info("Gebe Passwort ein...")
        keyboard.type_text(config["pc_password"])
        keyboard.press_enter()

        # Warte bis Desktop geladen ist
        desktop_wait = config.get("desktop_settle_time", 10)
        log.info("Warte %ds auf den Desktop...", desktop_wait)
        time.sleep(desktop_wait)

        # Browser mit Claude öffnen
        state["status"] = "opening_claude"
        log.info("Öffne Browser mit Claude...")
        browser = config.get("browser_command", "chrome")
        claude_url = config.get("claude_url", "https://claude.ai")
        keyboard.open_run_and_type(f"{browser} {claude_url}")

        # Kurz warten bis Browser geladen ist
        time.sleep(5)

        state["status"] = "ready"
        state["claude_open"] = True
        log.info("Claude ist geöffnet. System bereit.")

    except Exception as exc:
        state["status"] = "error"
        state["last_error"] = str(exc)
        log.exception("Fehler in der Startup-Sequenz")


# ── API-Endpunkte ─────────────────────────────────────────────────────────────

@app.route("/start-pc", methods=["POST"])
def start_pc():
    if monitor.is_online():
        return jsonify({"message": "PC ist bereits eingeschaltet."})

    if state["status"] == "starting":
        return jsonify({"message": "PC startet bereits..."})

    log.info("Sende WoL Magic Packet an %s", config["pc_mac"])
    send_wol(
        mac_address=config["pc_mac"],
        broadcast=config.get("wol_broadcast", "255.255.255.255"),
        port=config.get("wol_port", 9),
    )

    thread = threading.Thread(target=pc_startup_sequence, daemon=True)
    thread.start()

    return jsonify({"message": "WoL-Paket gesendet. PC startet, Login folgt automatisch."})


@app.route("/shutdown-pc", methods=["POST"])
def shutdown_pc():
    if not monitor.is_online():
        return jsonify({"message": "PC ist bereits aus."})

    log.info("Fahre PC herunter...")
    # Windows: shutdown /s /t 0 via Run-Dialog
    keyboard.open_run_and_type("shutdown /s /t 0")

    state["status"] = "offline"
    state["claude_open"] = False

    return jsonify({"message": "Shutdown-Befehl gesendet. PC fährt herunter."})


@app.route("/ask-claude", methods=["POST"])
def ask_claude():
    data = request.get_json(force=True)
    query = data.get("query", "").strip()

    if not query:
        return jsonify({"error": "Leere Anfrage."}), 400

    log.info("Claude-Anfrage: %s", query[:80])
    try:
        response = claude.ask(query)
        return jsonify({"response": response})
    except Exception as exc:
        log.exception("Fehler bei Claude-Anfrage")
        return jsonify({"error": str(exc)}), 500


@app.route("/status", methods=["GET"])
def get_status():
    online = monitor.is_online()
    lines = [
        f"PC:     {'Online' if online else 'Offline'}",
        f"Status: {state['status']}",
        f"Claude: {'Geöffnet' if state['claude_open'] else 'Nicht geöffnet'}",
        f"Chat:   {claude.get_history_summary()}",
    ]
    if state["last_error"]:
        lines.append(f"Fehler: {state['last_error']}")
    return jsonify({"status": "\n".join(lines)})


@app.route("/reset-chat", methods=["POST"])
def reset_chat():
    claude.reset_history()
    return jsonify({"message": "Gesprächsverlauf gelöscht."})


# ── Start ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    port = config.get("controller_port", 5000)
    log.info("Controller startet auf Port %d", port)
    app.run(host="0.0.0.0", port=port, debug=False)
