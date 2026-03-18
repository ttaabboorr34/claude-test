#!/usr/bin/env bash
# =============================================================================
# setup.sh – Raspberry Pi PC Controller Einrichtung
#
# Führe dieses Skript EINMALIG als root aus:
#   sudo bash setup.sh
#
# Unterstützte Hardware:
#   - Raspberry Pi Zero W / Zero 2 W
#   - Raspberry Pi 4 (USB-C Port = OTG-fähig)
#   - Raspberry Pi 5 (mit OTG-Adapter)
#
# WICHTIG: Pi Zero → USB-Kabel am "USB"-Port (nicht "PWR"), Pi 4 → USB-C Port
# =============================================================================

set -euo pipefail

RED='\033[0;31m'
GRN='\033[0;32m'
YLW='\033[1;33m'
NC='\033[0m'

info()  { echo -e "${GRN}[INFO]${NC}  $*"; }
warn()  { echo -e "${YLW}[WARN]${NC}  $*"; }
error() { echo -e "${RED}[ERROR]${NC} $*" >&2; }

# ── Pfade ─────────────────────────────────────────────────────────────────────
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$SCRIPT_DIR"

# ── Root-Prüfung ──────────────────────────────────────────────────────────────
if [[ $EUID -ne 0 ]]; then
    error "Bitte als root ausführen: sudo bash setup.sh"
    exit 1
fi

info "=== Raspberry Pi PC Controller Setup ==="
info "Projektverzeichnis: $PROJECT_DIR"

# ── 1. System-Pakete installieren ─────────────────────────────────────────────
info "Installiere System-Pakete..."
apt-get update -qq
apt-get install -y -qq \
    python3 python3-pip python3-venv \
    nodejs npm \
    iputils-ping \
    2>/dev/null

# ── 2. Python-Abhängigkeiten ──────────────────────────────────────────────────
info "Installiere Python-Abhängigkeiten..."
python3 -m venv "$PROJECT_DIR/.venv"
"$PROJECT_DIR/.venv/bin/pip" install -q --upgrade pip
"$PROJECT_DIR/.venv/bin/pip" install -q flask anthropic

# ── 3. Node.js-Abhängigkeiten (WhatsApp Bot) ──────────────────────────────────
info "Installiere Node.js-Abhängigkeiten..."
cd "$PROJECT_DIR/whatsapp_bot"
npm install --quiet
cd "$PROJECT_DIR"

# ── 4. USB HID Gadget konfigurieren ───────────────────────────────────────────
info "Konfiguriere USB HID Gadget..."

# dwc2 in /boot/config.txt aktivieren (nur wenn nicht schon vorhanden)
CONFIG_TXT="/boot/config.txt"
if ! grep -q "dtoverlay=dwc2" "$CONFIG_TXT" 2>/dev/null; then
    echo "dtoverlay=dwc2" >> "$CONFIG_TXT"
    info "dtoverlay=dwc2 zu $CONFIG_TXT hinzugefügt"
else
    info "dtoverlay=dwc2 bereits in $CONFIG_TXT vorhanden"
fi

# dwc2 + libcomposite in /etc/modules (nur wenn nicht vorhanden)
for mod in dwc2 libcomposite; do
    if ! grep -q "^$mod" /etc/modules 2>/dev/null; then
        echo "$mod" >> /etc/modules
        info "Modul $mod zu /etc/modules hinzugefügt"
    fi
done

# HID-Gadget-Einrichtungs-Skript erstellen
HID_SETUP="/usr/local/bin/setup_hid_gadget.sh"
cat > "$HID_SETUP" << 'HIDEOF'
#!/usr/bin/env bash
# Richtet den USB HID Keyboard Gadget ein.
# Wird automatisch beim Boot ausgeführt (via systemd).

set -e

GADGET_DIR="/sys/kernel/config/usb_gadget/keyboard"

# Aufräumen falls bereits vorhanden
if [[ -d "$GADGET_DIR" ]]; then
    echo "" > "$GADGET_DIR/UDC" 2>/dev/null || true
    rm -rf "$GADGET_DIR"
fi

modprobe libcomposite

mkdir -p "$GADGET_DIR"
cd "$GADGET_DIR"

# USB Gerätebeschreibung
echo 0x1d6b > idVendor       # Linux Foundation
echo 0x0104 > idProduct      # Multifunction Composite Gadget
echo 0x0100 > bcdDevice
echo 0x0200 > bcdUSB

mkdir -p strings/0x409
echo "fedcba9876543210"    > strings/0x409/serialnumber
echo "RaspiController"     > strings/0x409/manufacturer
echo "PC Controller KB"    > strings/0x409/product

mkdir -p configs/c.1/strings/0x409
echo "HID Keyboard Config" > configs/c.1/strings/0x409/configuration
echo 250                   > configs/c.1/MaxPower

# HID Keyboard Funktion
mkdir -p functions/hid.usb0
echo 1 > functions/hid.usb0/protocol   # Keyboard
echo 1 > functions/hid.usb0/subclass   # Boot Interface
echo 8 > functions/hid.usb0/report_length

# HID Report Descriptor: Standard-Tastatur
printf '\x05\x01\x09\x06\xa1\x01\x05\x07\x19\xe0\x29\xe7\x15\x00\x25\x01\x75\x01\x95\x08\x81\x02\x95\x01\x75\x08\x81\x03\x95\x05\x75\x01\x05\x08\x19\x01\x29\x05\x91\x02\x95\x01\x75\x03\x91\x03\x95\x06\x75\x08\x15\x00\x25\x65\x05\x07\x19\x00\x29\x65\x81\x00\xc0' \
    > functions/hid.usb0/report_desc

ln -s functions/hid.usb0 configs/c.1/

# Gadget aktivieren (UDC = USB Device Controller)
UDC=$(ls /sys/class/udc | head -1)
if [[ -z "$UDC" ]]; then
    echo "[HID Setup] FEHLER: Kein UDC gefunden. OTG nicht verfügbar?"
    exit 1
fi
echo "$UDC" > UDC

echo "[HID Setup] USB HID Keyboard Gadget aktiv ($UDC)"
HIDEOF

chmod +x "$HID_SETUP"

# ── 5. Systemd-Service für HID Gadget (Boot) ─────────────────────────────────
cat > /etc/systemd/system/hid-gadget.service << 'SVCEOF'
[Unit]
Description=USB HID Keyboard Gadget
After=local-fs.target
DefaultDependencies=no

[Service]
Type=oneshot
ExecStart=/usr/local/bin/setup_hid_gadget.sh
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
SVCEOF

systemctl daemon-reload
systemctl enable hid-gadget.service
info "HID Gadget systemd-Service aktiviert"

# ── 6. Systemd-Service für Python Controller ──────────────────────────────────
VENV_PYTHON="$PROJECT_DIR/.venv/bin/python"

cat > /etc/systemd/system/pc-controller.service << SVCEOF
[Unit]
Description=Raspberry Pi PC Controller API
After=network.target hid-gadget.service

[Service]
Type=simple
User=pi
WorkingDirectory=$PROJECT_DIR/src
ExecStart=$VENV_PYTHON main.py
Restart=on-failure
RestartSec=5
Environment="PYTHONUNBUFFERED=1"
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
SVCEOF

systemctl daemon-reload
systemctl enable pc-controller.service
info "PC Controller systemd-Service aktiviert"

# ── 7. Systemd-Service für WhatsApp Bot ──────────────────────────────────────
cat > /etc/systemd/system/whatsapp-bot.service << SVCEOF
[Unit]
Description=WhatsApp Bot für PC Controller
After=network.target pc-controller.service

[Service]
Type=simple
User=pi
WorkingDirectory=$PROJECT_DIR/whatsapp_bot
ExecStart=/usr/bin/node bot.js
Restart=on-failure
RestartSec=10
# PFLICHT: Eigene Nummer eintragen (Format: 49XXXXXXXXXXX@c.us)
Environment="ALLOWED_PHONE=49XXXXXXXXXX@c.us"
Environment="CONTROLLER_URL=http://localhost:5000"
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
SVCEOF

systemctl daemon-reload
systemctl enable whatsapp-bot.service
info "WhatsApp Bot systemd-Service aktiviert"

# ── 8. Zusammenfassung ────────────────────────────────────────────────────────
echo ""
echo -e "${GRN}╔══════════════════════════════════════════════════════════════╗${NC}"
echo -e "${GRN}║           Setup abgeschlossen!                              ║${NC}"
echo -e "${GRN}╚══════════════════════════════════════════════════════════════╝${NC}"
echo ""
warn "NÄCHSTE SCHRITTE:"
echo ""
echo "  1. config.json bearbeiten:"
echo "       nano $PROJECT_DIR/config.json"
echo "     → pc_mac:       MAC-Adresse deines PCs eintragen"
echo "     → pc_ip:        IP-Adresse deines PCs eintragen"
echo "     → claude_api_key: API-Key von console.anthropic.com"
echo ""
echo "  2. Telefonnummer in den WhatsApp-Service eintragen:"
echo "       nano /etc/systemd/system/whatsapp-bot.service"
echo "     → ALLOWED_PHONE=49DEINENUMMER@c.us"
echo "     Danach: sudo systemctl daemon-reload"
echo ""
echo "  3. Pi neustarten:"
echo "       sudo reboot"
echo ""
echo "  4. Nach dem Neustart QR-Code scannen:"
echo "       sudo journalctl -u whatsapp-bot -f"
echo ""
echo "  5. In Windows: Wake-on-LAN im BIOS aktivieren"
echo "     (Einstellung heißt oft 'Wake on PCI-E' oder 'PME')"
echo ""
