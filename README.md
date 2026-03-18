# Raspberry Pi PC Controller via WhatsApp

Steuere deinen Windows-PC ferngesteuert über WhatsApp:
- **PC einschalten** (Wake-on-LAN)
- **Automatisch einloggen** (USB HID Tastatur-Emulation)
- **Claude im Browser öffnen**
- **Fragen an Claude stellen** und Antworten auf WhatsApp empfangen

---

## Architektur

```
Handy (WhatsApp)
      │
      │  WhatsApp
      ▼
Raspberry Pi
  ├─ whatsapp_bot/bot.js     ← WhatsApp Bot (Node.js)
  ├─ src/main.py             ← REST API Controller (Flask)
  ├─ src/wol.py              ← Wake-on-LAN Magic Packet
  ├─ src/hid_keyboard.py     ← USB Tastatur-Emulation
  ├─ src/pc_monitor.py       ← PC Ping-Überwachung
  └─ src/claude_client.py    ← Claude API Client
      │                │
      │ WoL (UDP)      │ USB (HID)
      ▼                ▼
    PC              PC Tastatur
```

---

## Hardware-Voraussetzungen

| Komponente | Beschreibung |
|---|---|
| Raspberry Pi | Zero W / Zero 2 W **oder** Pi 4 / Pi 5 |
| USB-Kabel | Pi → PC (für HID-Emulation) |
| Ethernet-Kabel | Pi → Router (für WoL + Internet) |
| Netzteil | Für den Pi (separat vom PC) |

**Pi Zero:** USB-Kabel am `USB`-Port anschließen (nicht `PWR`).
**Pi 4:** USB-C-Port verwenden.

---

## Einrichtung

### 1. Dateien auf den Pi kopieren

```bash
git clone <dieses-repo> ~/raspi-pc-control
cd ~/raspi-pc-control
```

### 2. Setup-Skript ausführen

```bash
sudo bash setup.sh
```

Das Skript installiert alle Abhängigkeiten, konfiguriert den USB HID Gadget und
richtet systemd-Services ein.

### 3. config.json anpassen

```bash
nano config.json
```

| Feld | Beschreibung | Beispiel |
|---|---|---|
| `pc_mac` | MAC-Adresse des PCs | `"AA:BB:CC:DD:EE:FF"` |
| `pc_ip` | Lokale IP des PCs | `"192.168.1.100"` |
| `pc_password` | Windows-Passwort | `"5005"` |
| `wol_broadcast` | Netzwerk-Broadcast | `"192.168.1.255"` |
| `claude_api_key` | API-Key von [console.anthropic.com](https://console.anthropic.com) | `"sk-ant-..."` |
| `browser_command` | Browser-Befehl | `"chrome"` oder `"msedge"` |

### 4. Telefonnummer eintragen

```bash
sudo nano /etc/systemd/system/whatsapp-bot.service
# ALLOWED_PHONE=49DEINENUMMER@c.us  (Landesvorwahl ohne +, dann Nummer)
sudo systemctl daemon-reload
```

### 5. Pi neustarten

```bash
sudo reboot
```

### 6. WhatsApp QR-Code scannen

```bash
sudo journalctl -u whatsapp-bot -f
```

Den QR-Code in WhatsApp → **Verknüpfte Geräte** → **Gerät hinzufügen** scannen.

---

## Wake-on-LAN am PC aktivieren

**BIOS:**
- Einstellung suchen: `Wake on LAN`, `Wake on PCI-E`, `PME`, `Network Wake Up`
- Auf `Enabled` setzen

**Windows (Netzwerkkarte):**
1. Geräte-Manager → Netzwerkadapter → Eigenschaften
2. Energieverwaltung → „Gerät kann den Computer aus dem Ruhezustand aktivieren" ✓
3. Erweitert → `Wake on Magic Packet` → Aktiviert

**MAC-Adresse des PCs herausfinden:**
```
ipconfig /all   # Windows (unter "Physische Adresse")
ip a            # Linux
```

---

## WhatsApp Befehle

| Befehl | Funktion |
|---|---|
| `/start` | PC einschalten + automatisch einloggen + Claude öffnen |
| `/status` | Aktuellen Status anzeigen |
| `/anfrage Deine Frage` | Frage an Claude stellen |
| `/shutdown` | PC herunterfahren |
| `/reset` | Claude-Gesprächsverlauf zurücksetzen |
| `/hilfe` | Befehlsübersicht |

**Beispiel-Ablauf:**
```
Du:  /start
Pi:  ⏳ Sende Wake-on-LAN Paket...
Pi:  ✅ WoL-Paket gesendet. PC startet...
Pi:  ✅ Claude ist geöffnet und bereit!

Du:  /anfrage Was ist die Hauptstadt von Frankreich?
Pi:  🤔 Frage Claude...
Pi:  Die Hauptstadt von Frankreich ist Paris.

Du:  /shutdown
Pi:  ✅ Shutdown-Befehl gesendet. PC fährt herunter.
```

---

## Services verwalten

```bash
# Status prüfen
sudo systemctl status pc-controller
sudo systemctl status whatsapp-bot

# Logs ansehen
sudo journalctl -u pc-controller -f
sudo journalctl -u whatsapp-bot -f

# Manuell neu starten
sudo systemctl restart pc-controller
sudo systemctl restart whatsapp-bot
```

---

## Projektstruktur

```
raspi-pc-control/
├── config.json              ← Konfiguration (MAC, IP, Passwort, API-Key)
├── setup.sh                 ← Einmaliges Einrichtungs-Skript
├── requirements.txt         ← Python-Abhängigkeiten
├── src/
│   ├── main.py              ← Flask REST API (Controller)
│   ├── wol.py               ← Wake-on-LAN
│   ├── hid_keyboard.py      ← USB HID Tastatur-Emulation
│   ├── pc_monitor.py        ← PC Ping-Überwachung
│   └── claude_client.py     ← Claude API Client
└── whatsapp_bot/
    ├── package.json         ← Node.js Abhängigkeiten
    └── bot.js               ← WhatsApp Bot
```

---

## Sicherheitshinweise

- `config.json` enthält dein Windows-Passwort und den Claude API-Key.
  Stelle sicher, dass die Datei **nicht öffentlich zugänglich** ist.
- Der WhatsApp-Bot akzeptiert nur Nachrichten von deiner eingetragenen Nummer.
- Der Flask-Controller läuft nur lokal (localhost) und ist von außen nicht erreichbar.
