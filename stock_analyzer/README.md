# Stock Screenshot Analyzer

Minimalistische Web-App: Chart-Screenshot hochladen → **LONG / SHORT / WAIT**
mit Begründung. Zusätzlich ein Kalender für Quartalszahlen.

Zwei Engines:
- **Claude Vision (Opus 5)** — falls `ANTHROPIC_API_KEY` (oder `claude_api_key`
  in `../config.json`) gesetzt ist.
- **Heuristik (offline)** — Fallback ohne Key. Kombiniert drei Signale:
  1. **Chart-Farbanalyse** — Anteil grüner vs. roter Kerzen, vertikale
     Position (Bull über Bear = Aufwärts), horizontales Momentum.
  2. **News-Sentiment** — Schlagzeilen per RSS von Yahoo Finance und Google
     News zum Ticker, Bewertung mit DE/EN-Wortliste.
  3. **Event-Nähe** — Tage bis zum nächsten Eintrag im Quartalszahlen-
     Kalender. ≤ 2 Tage → automatisch WAIT (Event-Risiko).

  Gewichtung 45 / 35 / 20 %; ohne erreichbare News wird die News-Gewichtung
  auf Bild (70 %) und Event (30 %) umverteilt.

## Start

```bash
pip install -r ../requirements.txt          # flask + anthropic
export ANTHROPIC_API_KEY=sk-ant-...          # oder claude_api_key in ../config.json
python app.py                                # http://127.0.0.1:5001
```

## Features

- **Screenshot-Upload** per Drag&Drop, Klick oder Einfügen (Zwischenablage).
- **Empfehlung**: LONG / SHORT / WAIT + Confidence, Risiko, Entry, Stop, Ziel.
- **Kalender**: lokale JSON (`earnings.json`), Einträge hinzufügen/löschen,
  Farbcode für heute / diese Woche / vergangen.

## Endpunkte

| Methode | Pfad | Zweck |
|---|---|---|
| `GET`  | `/` | UI |
| `POST` | `/api/analyze` | Multipart-Upload `screenshot`, optional `hint` |
| `GET`  | `/api/earnings` | Alle Termine |
| `POST` | `/api/earnings` | `{ticker, date, name?, note?}` |
| `DELETE` | `/api/earnings/<ticker>/<date>` | Löschen |

## Hinweis

Ausgaben sind keine Anlageberatung, sondern eine automatisierte Zweitmeinung.
