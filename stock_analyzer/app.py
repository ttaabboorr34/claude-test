"""Stock-Screenshot-Analyse mit Claude Vision + Quartalszahlen-Kalender."""
from __future__ import annotations

import base64
import json
import os
import re
from datetime import date, datetime
from pathlib import Path

import anthropic
from flask import Flask, jsonify, render_template, request

import heuristic  # local module


BASE_DIR = Path(__file__).resolve().parent
EARNINGS_FILE = BASE_DIR / "earnings.json"
CONFIG_FILE = BASE_DIR.parent / "config.json"

ALLOWED_MEDIA = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
    "gif": "image/gif",
}
MAX_UPLOAD_BYTES = 8 * 1024 * 1024

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES


def _load_api_key() -> str | None:
    key = os.environ.get("ANTHROPIC_API_KEY")
    if key:
        return key
    if CONFIG_FILE.exists():
        try:
            cfg = json.loads(CONFIG_FILE.read_text())
        except json.JSONDecodeError:
            return None
        val = cfg.get("claude_api_key") or cfg.get("anthropic_api_key")
        if val and not val.startswith("YOUR_"):
            return val
    return None


def _client() -> anthropic.Anthropic:
    key = _load_api_key()
    if key:
        return anthropic.Anthropic(api_key=key)
    return anthropic.Anthropic()


def _load_earnings() -> list[dict]:
    if not EARNINGS_FILE.exists():
        return _seed_earnings()
    try:
        data = json.loads(EARNINGS_FILE.read_text())
    except json.JSONDecodeError:
        return []
    return sorted(data, key=lambda e: e.get("date", ""))


def _save_earnings(items: list[dict]) -> None:
    EARNINGS_FILE.write_text(json.dumps(items, indent=2, ensure_ascii=False))


def _seed_earnings() -> list[dict]:
    year = date.today().year
    seed = [
        {"ticker": "AAPL", "name": "Apple", "date": f"{year}-01-30", "note": "Q1"},
        {"ticker": "MSFT", "name": "Microsoft", "date": f"{year}-01-28", "note": "Q2"},
        {"ticker": "NVDA", "name": "Nvidia", "date": f"{year}-02-26", "note": "Q4"},
        {"ticker": "TSLA", "name": "Tesla", "date": f"{year}-01-29", "note": "Q4"},
        {"ticker": "GOOGL", "name": "Alphabet", "date": f"{year}-02-04", "note": "Q4"},
        {"ticker": "AMZN", "name": "Amazon", "date": f"{year}-02-05", "note": "Q4"},
        {"ticker": "META", "name": "Meta", "date": f"{year}-01-29", "note": "Q4"},
        {"ticker": "SAP", "name": "SAP", "date": f"{year}-01-28", "note": "Q4"},
    ]
    _save_earnings(seed)
    return seed


SYSTEM_PROMPT = """Du bist ein erfahrener Trading-Analyst für Aktien-Charts.
Analysiere den bereitgestellten Screenshot eines Aktien-Charts und gib eine
klare Handelsempfehlung ab: LONG, SHORT oder WAIT.

Berücksichtige, sofern im Bild erkennbar:
- Trendrichtung (kurz-, mittel-, langfristig)
- Wichtige Unterstützungs- und Widerstandszonen
- Momentum-Indikatoren (RSI, MACD, Volumen)
- Chart-Muster (Doppel-Top, Flagge, Dreieck, etc.)
- Kerzenformationen

Antworte AUSSCHLIESSLICH mit einem JSON-Objekt in dieser Form:
{
  "recommendation": "LONG" | "SHORT" | "WAIT",
  "confidence": 0-100,
  "ticker": "erkanntes Ticker-Symbol oder null",
  "timeframe": "erkannter Zeitrahmen oder null",
  "reasoning": "1-3 Sätze deutsche Begründung",
  "signals": ["kurze", "Stichpunkte", "was du siehst"],
  "entry": "empfohlener Einstieg oder null",
  "stop_loss": "empfohlener Stop oder null",
  "target": "Kursziel oder null",
  "risk": "LOW" | "MEDIUM" | "HIGH"
}
Keine Erklärung außerhalb des JSON."""


def _extract_json(text: str) -> dict:
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError("Keine JSON-Antwort vom Modell erhalten.")
    return json.loads(match.group(0))


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/analyze", methods=["POST"])
def analyze():
    if "screenshot" not in request.files:
        return jsonify({"error": "Kein Screenshot hochgeladen."}), 400
    upload = request.files["screenshot"]
    if not upload.filename:
        return jsonify({"error": "Leerer Dateiname."}), 400

    ext = upload.filename.rsplit(".", 1)[-1].lower()
    if ext not in ALLOWED_MEDIA:
        return jsonify({"error": f"Format nicht unterstützt: {ext}"}), 400

    raw = upload.read()
    if not raw:
        return jsonify({"error": "Datei ist leer."}), 400

    hint = (request.form.get("hint") or "").strip()
    ticker_form = (request.form.get("ticker") or "").strip().upper() or None
    engine = (request.form.get("engine") or "").strip().lower()

    # Ohne API-Key -> Heuristik. Auch erzwingbar per engine=heuristic.
    if engine == "heuristic" or not _load_api_key():
        result = heuristic.analyze(
            raw_image=raw,
            ticker=ticker_form,
            earnings=_load_earnings(),
            hint=hint,
        )
        result["_analyzed_at"] = datetime.utcnow().isoformat(timespec="seconds") + "Z"
        return jsonify(result)

    b64 = base64.standard_b64encode(raw).decode("utf-8")
    user_text = "Analysiere diesen Chart und gib eine Empfehlung."
    if hint:
        user_text += f"\n\nZusatzinfo: {hint}"

    try:
        client = _client()
        response = client.messages.create(
            model="claude-opus-5",
            max_tokens=2000,
            system=SYSTEM_PROMPT,
            thinking={"type": "adaptive"},
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": ALLOWED_MEDIA[ext],
                                "data": b64,
                            },
                        },
                        {"type": "text", "text": user_text},
                    ],
                }
            ],
        )
    except anthropic.AuthenticationError:
        return jsonify({"error": "Kein gültiger Claude-API-Key. Setze ANTHROPIC_API_KEY oder claude_api_key in config.json."}), 401
    except anthropic.APIStatusError as exc:
        return jsonify({"error": f"API-Fehler: {exc.message}"}), 502
    except anthropic.APIConnectionError:
        return jsonify({"error": "Verbindung zur Claude-API fehlgeschlagen."}), 502

    text = next((b.text for b in response.content if b.type == "text"), "")
    try:
        result = _extract_json(text)
    except (ValueError, json.JSONDecodeError):
        return jsonify({"error": "Antwort konnte nicht geparst werden.", "raw": text}), 500

    rec = str(result.get("recommendation", "")).upper()
    if rec not in {"LONG", "SHORT", "WAIT"}:
        result["recommendation"] = "WAIT"
    result["_analyzed_at"] = datetime.utcnow().isoformat(timespec="seconds") + "Z"
    result.setdefault("engine", "claude")
    return jsonify(result)


@app.route("/api/status")
def status():
    return jsonify({"engine": "claude" if _load_api_key() else "heuristic"})


@app.route("/api/earnings", methods=["GET"])
def list_earnings():
    return jsonify(_load_earnings())


@app.route("/api/earnings", methods=["POST"])
def add_earnings():
    payload = request.get_json(silent=True) or {}
    ticker = (payload.get("ticker") or "").strip().upper()
    d = (payload.get("date") or "").strip()
    if not ticker or not d:
        return jsonify({"error": "ticker und date erforderlich."}), 400
    try:
        datetime.strptime(d, "%Y-%m-%d")
    except ValueError:
        return jsonify({"error": "date muss YYYY-MM-DD sein."}), 400
    entry = {
        "ticker": ticker,
        "name": (payload.get("name") or "").strip() or ticker,
        "date": d,
        "note": (payload.get("note") or "").strip(),
    }
    items = _load_earnings()
    items = [e for e in items if not (e["ticker"] == ticker and e["date"] == d)]
    items.append(entry)
    items.sort(key=lambda e: e["date"])
    _save_earnings(items)
    return jsonify(entry), 201


@app.route("/api/earnings/<ticker>/<d>", methods=["DELETE"])
def delete_earnings(ticker: str, d: str):
    items = _load_earnings()
    new = [e for e in items if not (e["ticker"] == ticker.upper() and e["date"] == d)]
    if len(new) == len(items):
        return jsonify({"error": "Eintrag nicht gefunden."}), 404
    _save_earnings(new)
    return jsonify({"ok": True})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5001"))
    app.run(host="127.0.0.1", port=port, debug=True)
