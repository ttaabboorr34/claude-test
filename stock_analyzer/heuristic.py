"""Fallback-Analyse ohne LLM: kombiniert Chart-Bild, News-Sentiment und
Quartalszahlen-Nähe zu einer LONG/SHORT/WAIT-Empfehlung.

Drei Signale, jeweils Score in [-1, +1]:
  - image_score:   Trend aus Kerzenfarben und links/rechts-Vergleich
  - news_score:    Sentiment aus RSS-Schlagzeilen (Yahoo Finance)
  - event_score:   Nähe zu Quartalszahlen (nahe Termine -> WAIT-Bias)

Kombiniert gewichtet zu einer Gesamt-Empfehlung.
"""
from __future__ import annotations

import io
import re
import ssl
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime
from typing import Iterable

from PIL import Image

# ---------------------------------------------------------------------------
# Sentiment-Wortlisten (DE + EN)
# ---------------------------------------------------------------------------
POSITIVE_WORDS = {
    # EN
    "beat", "beats", "surge", "surges", "soar", "soars", "jump", "jumps",
    "rally", "rallies", "gain", "gains", "profit", "profits", "record",
    "upgrade", "upgraded", "outperform", "buy", "bullish", "growth",
    "expand", "expands", "raises", "raised", "guidance", "strong",
    "positive", "boost", "boosts", "beat estimates", "top", "tops",
    "breakthrough", "approved", "wins", "won", "partnership",
    # DE
    "steigt", "steigen", "gewinn", "rekord", "übertrifft", "positiv",
    "kaufempfehlung", "wachstum", "erhöht", "prognose angehoben",
    "stark", "starke", "gestiegen", "durchbruch", "erfolgreich",
    "übernahme", "kooperation",
}

NEGATIVE_WORDS = {
    # EN
    "miss", "misses", "plunge", "plunges", "fall", "falls", "drop",
    "drops", "loss", "losses", "decline", "declines", "downgrade",
    "downgraded", "underperform", "sell", "bearish", "cut", "cuts",
    "warns", "warning", "slump", "slumps", "tumble", "tumbles",
    "weak", "negative", "layoff", "layoffs", "lawsuit", "probe",
    "investigation", "recall", "delay", "delayed", "fraud",
    # DE
    "verliert", "verlust", "verluste", "einbruch", "warnt", "gewinnwarnung",
    "verkaufsempfehlung", "schwach", "schwache", "gefallen", "fällt",
    "ermittlungen", "klage", "rückruf", "entlassungen", "prognose gesenkt",
    "abwärts", "einbrechen", "einbrach",
}

USER_AGENT = "Mozilla/5.0 (StockAnalyzer/1.0)"
NEWS_TIMEOUT = 4.0


# ---------------------------------------------------------------------------
# Signal 1: Chart-Bild
# ---------------------------------------------------------------------------
def analyze_image(raw: bytes) -> dict:
    """Grobe Trend-Schätzung aus Kerzenfarben und Verteilung links vs. rechts."""
    try:
        img = Image.open(io.BytesIO(raw)).convert("RGB")
    except Exception as exc:
        return {"score": 0.0, "signals": [f"Bild nicht lesbar: {exc}"]}

    w, h = img.size
    # Zuschnitt: mittleres 80 % (Legende/Toolbar oben/unten wegschneiden)
    img = img.crop((int(w * 0.02), int(h * 0.1), int(w * 0.98), int(h * 0.9)))
    # Runterskalieren für Performance
    max_side = 400
    if max(img.size) > max_side:
        ratio = max_side / max(img.size)
        img = img.resize((int(img.size[0] * ratio), int(img.size[1] * ratio)))

    pixels = img.load()
    w2, h2 = img.size
    total_bull = total_bear = 0
    sum_y_bull = sum_y_bear = 0
    sum_x_bull = sum_x_bear = 0
    bull_right_x = bear_right_x = 0  # Summe x-Werte gewichtet für Trend

    for y in range(h2):
        for x in range(w2):
            r, g, b = pixels[x, y]
            is_green = g > 130 and g > r + 25 and g > b + 15
            is_red = r > 130 and r > g + 25 and r > b + 15
            if is_green:
                total_bull += 1
                sum_y_bull += y
                sum_x_bull += x
            elif is_red:
                total_bear += 1
                sum_y_bear += y
                sum_x_bear += x

    total = total_bull + total_bear
    signals: list[str] = []

    if total < 50:
        return {
            "score": 0.0,
            "signals": ["Zu wenig Kerzenfarbe erkannt — kein zuverlässiger Chart-Trend."],
            "bull_pixels": total_bull,
            "bear_pixels": total_bear,
        }

    # Anteil bullisch
    bull_ratio = total_bull / total  # 0..1
    color_score = (bull_ratio - 0.5) * 2  # -1..+1

    # Trend aus vertikaler Position: y=0 ist oben (hoher Preis).
    # Wenn Bull-Kerzen im Mittel HÖHER (kleineres y) als Bear-Kerzen liegen
    # -> Kurs steigt aktuell.
    trend_score = 0.0
    if total_bull > 20 and total_bear > 20:
        mean_y_bull = sum_y_bull / total_bull
        mean_y_bear = sum_y_bear / total_bear
        # Normalisiert auf Chart-Höhe, positive Werte = Bull über Bear = bullisch
        diff = (mean_y_bear - mean_y_bull) / h2
        trend_score = max(-1.0, min(1.0, diff * 4))

    # Zusätzlich: horizontales Momentum. Sind Bull-Pixel im Mittel weiter
    # rechts als Bear-Pixel -> jüngere Kerzen bullisch.
    momentum_score = 0.0
    if total_bull > 20 and total_bear > 20:
        mean_x_bull = sum_x_bull / total_bull
        mean_x_bear = sum_x_bear / total_bear
        mdiff = (mean_x_bull - mean_x_bear) / w2
        momentum_score = max(-1.0, min(1.0, mdiff * 4))

    score = 0.5 * color_score + 0.3 * trend_score + 0.2 * momentum_score
    score = max(-1.0, min(1.0, score))

    signals.append(f"Bullische Kerzen: {int(bull_ratio * 100)} %")
    if trend_score > 0.15:
        signals.append("Bullische Kerzen liegen im Chart höher (Aufwärts)")
    elif trend_score < -0.15:
        signals.append("Bärische Kerzen liegen im Chart höher (Abwärts)")
    if momentum_score > 0.15:
        signals.append("Jüngere (rechte) Kerzen überwiegend bullisch")
    elif momentum_score < -0.15:
        signals.append("Jüngere (rechte) Kerzen überwiegend bärisch")

    return {
        "score": score,
        "signals": signals,
        "bull_pixels": total_bull,
        "bear_pixels": total_bear,
    }


# ---------------------------------------------------------------------------
# Signal 2: News-Sentiment
# ---------------------------------------------------------------------------
def _fetch_url(url: str) -> str | None:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        ctx = ssl.create_default_context()
        with urllib.request.urlopen(req, timeout=NEWS_TIMEOUT, context=ctx) as resp:
            return resp.read().decode("utf-8", errors="ignore")
    except Exception:
        return None


def fetch_news(ticker: str) -> list[str]:
    """RSS-Schlagzeilen von Yahoo Finance und Google News (falls Netz erreichbar)."""
    ticker = ticker.strip().upper()
    if not ticker:
        return []
    urls = [
        f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={ticker}&region=US&lang=en-US",
        f"https://news.google.com/rss/search?q={ticker}+stock&hl=en-US&gl=US&ceid=US:en",
    ]
    titles: list[str] = []
    for url in urls:
        body = _fetch_url(url)
        if not body:
            continue
        try:
            root = ET.fromstring(body)
        except ET.ParseError:
            continue
        for item in root.iter("item"):
            title_el = item.find("title")
            if title_el is not None and title_el.text:
                titles.append(title_el.text.strip())
        if len(titles) >= 15:
            break
    # Duplikate entfernen, Reihenfolge behalten
    seen: set[str] = set()
    unique = []
    for t in titles:
        if t not in seen:
            seen.add(t)
            unique.append(t)
    return unique[:15]


def score_headlines(headlines: Iterable[str]) -> tuple[float, list[str], int]:
    """Sentiment-Score in [-1, +1] plus die drei stärksten Signal-Zeilen."""
    pos = 0
    neg = 0
    strong: list[tuple[int, str]] = []
    for line in headlines:
        low = line.lower()
        tokens = re.findall(r"[a-zäöüß]+", low)
        p = sum(1 for t in tokens if t in POSITIVE_WORDS)
        n = sum(1 for t in tokens if t in NEGATIVE_WORDS)
        # Auch Zwei-Wort-Phrasen prüfen
        for phrase in ("beat estimates", "prognose angehoben", "prognose gesenkt"):
            if phrase in low:
                if phrase in POSITIVE_WORDS or "angehoben" in phrase or "beat" in phrase:
                    p += 1
                else:
                    n += 1
        pos += p
        neg += n
        if p or n:
            strong.append((p - n, line))

    total = pos + neg
    if total == 0:
        return 0.0, [], 0
    score = (pos - neg) / total  # -1..+1
    strong.sort(key=lambda x: abs(x[0]), reverse=True)
    return score, [h for _, h in strong[:3]], len(list(headlines)) if False else 0


# ---------------------------------------------------------------------------
# Signal 3: Nähe zu Quartalszahlen
# ---------------------------------------------------------------------------
def earnings_proximity(ticker: str | None, earnings: list[dict]) -> tuple[int | None, str | None]:
    """Tage bis zum nächsten Earnings-Termin für den Ticker (None wenn keiner)."""
    if not ticker:
        return None, None
    ticker = ticker.upper()
    today = date.today()
    upcoming = []
    for e in earnings:
        if e.get("ticker", "").upper() != ticker:
            continue
        try:
            d = datetime.strptime(e["date"], "%Y-%m-%d").date()
        except (KeyError, ValueError):
            continue
        if d >= today:
            upcoming.append((d, e.get("note", "")))
    if not upcoming:
        return None, None
    upcoming.sort()
    d, note = upcoming[0]
    return (d - today).days, note


def event_score(days: int | None) -> float:
    """Negativer Score nahe an Earnings (Event-Risiko -> eher WAIT)."""
    if days is None:
        return 0.0
    if days <= 1:
        return -0.9
    if days <= 3:
        return -0.6
    if days <= 7:
        return -0.3
    return 0.0


# ---------------------------------------------------------------------------
# Kombination
# ---------------------------------------------------------------------------
def _label_for(score: float, event_days: int | None) -> tuple[str, int]:
    """Empfehlung + Confidence in % ableiten."""
    # Wenn Earnings sehr nah: immer WAIT unabhängig vom Trend
    if event_days is not None and event_days <= 2:
        return "WAIT", 70
    if abs(score) < 0.15:
        return "WAIT", int(50 + (0.15 - abs(score)) * 100)
    if score > 0:
        return "LONG", int(min(90, 50 + score * 60))
    return "SHORT", int(min(90, 50 + abs(score) * 60))


def analyze(
    raw_image: bytes,
    ticker: str | None,
    earnings: list[dict],
    hint: str = "",
) -> dict:
    """Vollständige heuristische Analyse."""
    # Ticker aus hint extrahieren falls nicht übergeben
    if not ticker and hint:
        m = re.search(r"\b([A-Z]{1,5})\b", hint)
        if m:
            ticker = m.group(1)

    img = analyze_image(raw_image)
    headlines = fetch_news(ticker) if ticker else []
    news_score, top_headlines, _ = score_headlines(headlines)
    days_to_earnings, earnings_note = earnings_proximity(ticker, earnings)
    ev_score = event_score(days_to_earnings)

    # Gewichtung: Bild 45 %, News 35 %, Event 20 %
    weights = {"image": 0.45, "news": 0.35, "event": 0.20}
    if not headlines:
        # Ohne News: Bild höher gewichten
        weights = {"image": 0.7, "news": 0.0, "event": 0.3}

    combined = (
        weights["image"] * img["score"]
        + weights["news"] * news_score
        + weights["event"] * ev_score
    )
    combined = max(-1.0, min(1.0, combined))

    recommendation, confidence = _label_for(combined, days_to_earnings)

    signals: list[str] = list(img["signals"])
    if headlines:
        polarity = "positiv" if news_score > 0.1 else "negativ" if news_score < -0.1 else "neutral"
        signals.append(f"News-Sentiment {polarity} ({len(headlines)} Schlagzeilen)")
        for h in top_headlines:
            signals.append(f"» {h[:110]}")
    elif ticker:
        signals.append(f"Keine News erreichbar für {ticker} (offline oder RSS blockiert)")
    else:
        signals.append("Kein Ticker angegeben — News nicht abgerufen")

    if days_to_earnings is not None:
        note = f" ({earnings_note})" if earnings_note else ""
        if days_to_earnings == 0:
            signals.append(f"Quartalszahlen HEUTE{note} — hohes Event-Risiko")
        else:
            signals.append(f"Quartalszahlen in {days_to_earnings} Tagen{note}")

    reasoning_parts = []
    if img["score"] > 0.15:
        reasoning_parts.append("Chart-Bild zeigt bullische Tendenz")
    elif img["score"] < -0.15:
        reasoning_parts.append("Chart-Bild zeigt bärische Tendenz")
    else:
        reasoning_parts.append("Chart ohne klare Richtung")
    if news_score > 0.1:
        reasoning_parts.append("News positiv")
    elif news_score < -0.1:
        reasoning_parts.append("News negativ")
    if days_to_earnings is not None and days_to_earnings <= 7:
        reasoning_parts.append(f"Earnings-Termin in {days_to_earnings} Tagen")
    reasoning = ". ".join(reasoning_parts) + "."

    if abs(combined) > 0.4:
        risk = "MEDIUM"
    elif days_to_earnings is not None and days_to_earnings <= 3:
        risk = "HIGH"
    else:
        risk = "HIGH" if abs(combined) < 0.15 else "MEDIUM"

    return {
        "recommendation": recommendation,
        "confidence": confidence,
        "ticker": ticker,
        "timeframe": None,
        "reasoning": reasoning,
        "signals": signals,
        "entry": None,
        "stop_loss": None,
        "target": None,
        "risk": risk,
        "engine": "heuristic",
        "components": {
            "image": round(img["score"], 3),
            "news": round(news_score, 3),
            "event": round(ev_score, 3),
            "combined": round(combined, 3),
            "days_to_earnings": days_to_earnings,
            "headlines_fetched": len(headlines),
        },
    }
