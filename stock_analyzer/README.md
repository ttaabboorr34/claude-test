# Stock Screenshot Analyzer

Minimalistische Web-App: Chart-Screenshot hochladen → Claude Vision (Opus 5)
gibt **LONG / SHORT / WAIT** mit Begründung. Zusätzlich ein Kalender für
Quartalszahlen.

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
