/**
 * WhatsApp Bot zur Steuerung des Raspberry Pi PC Controllers
 *
 * Befehle (werden nur von der konfigurierten Nummer akzeptiert):
 *   /start              → PC einschalten + automatisch einloggen + Claude öffnen
 *   /status             → Aktuellen Status abfragen
 *   /anfrage <Text>     → Anfrage an Claude schicken und Antwort zurückbekommen
 *   /shutdown           → PC herunterfahren
 *   /reset              → Claude Gesprächsverlauf zurücksetzen
 *   /hilfe              → Befehlsübersicht anzeigen
 *
 * Voraussetzung:
 *   - ALLOWED_PHONE=49XXXXXXXXXX@c.us in der Umgebung gesetzt
 *   - CONTROLLER_URL=http://localhost:5000 (oder angepasst)
 *   - npm install ausgeführt
 */

"use strict";

const { Client, LocalAuth } = require("whatsapp-web.js");
const qrcode  = require("qrcode-terminal");
const axios   = require("axios");

// ── Konfiguration ─────────────────────────────────────────────────────────────

const CONTROLLER_URL = process.env.CONTROLLER_URL || "http://localhost:5000";
const ALLOWED_PHONE  = process.env.ALLOWED_PHONE;   // z.B. "4915XXXXXXXX@c.us"

if (!ALLOWED_PHONE) {
    console.error("[FEHLER] Umgebungsvariable ALLOWED_PHONE ist nicht gesetzt.");
    console.error("  Beispiel: export ALLOWED_PHONE=4915XXXXXXXXX@c.us");
    process.exit(1);
}

// ── WhatsApp Client ───────────────────────────────────────────────────────────

const client = new Client({
    authStrategy: new LocalAuth({ dataPath: "./.wwebjs_auth" }),
    puppeteer: {
        args: [
            "--no-sandbox",
            "--disable-setuid-sandbox",
            "--disable-dev-shm-usage",   // wichtig auf Pi (wenig RAM)
        ],
    },
});

// ── Hilfsfunktionen ───────────────────────────────────────────────────────────

async function apiPost(path, body = {}) {
    const res = await axios.post(`${CONTROLLER_URL}${path}`, body, { timeout: 60000 });
    return res.data;
}

async function apiGet(path) {
    const res = await axios.get(`${CONTROLLER_URL}${path}`, { timeout: 10000 });
    return res.data;
}

function helpText() {
    return [
        "📋 *Verfügbare Befehle:*",
        "",
        "*/start*         – PC einschalten & Claude öffnen",
        "*/status*        – Aktuellen Status anzeigen",
        "*/anfrage* <Text> – Frage an Claude stellen",
        "*/shutdown*      – PC herunterfahren",
        "*/reset*         – Gesprächsverlauf zurücksetzen",
        "*/hilfe*         – Diese Übersicht",
    ].join("\n");
}

// ── Event-Handler ─────────────────────────────────────────────────────────────

client.on("qr", (qr) => {
    console.log("\n[WhatsApp] QR-Code scannen:");
    qrcode.generate(qr, { small: true });
    console.log("(Öffne WhatsApp → Verknüpfte Geräte → Gerät hinzufügen)\n");
});

client.on("ready", () => {
    console.log("[WhatsApp] Bot ist bereit. Warte auf Nachrichten...");
    console.log(`[WhatsApp] Akzeptiere Nachrichten nur von: ${ALLOWED_PHONE}`);
});

client.on("auth_failure", (msg) => {
    console.error("[WhatsApp] Authentifizierung fehlgeschlagen:", msg);
});

client.on("disconnected", (reason) => {
    console.warn("[WhatsApp] Verbindung getrennt:", reason);
});

client.on("message", async (msg) => {
    // Nur Nachrichten von der erlaubten Nummer verarbeiten
    if (msg.from !== ALLOWED_PHONE) return;

    const text = msg.body.trim();
    console.log(`[Eingehend] ${text}`);

    try {
        // ── /start ────────────────────────────────────────────────────────────
        if (text === "/start") {
            await msg.reply("⏳ Sende Wake-on-LAN Paket...");
            const data = await apiPost("/start-pc");
            await msg.reply(`✅ ${data.message}\n\nIch melde mich wenn Claude geöffnet ist!`);

            // Polling: Warte auf Status "ready"
            pollUntilReady(msg);

        // ── /status ───────────────────────────────────────────────────────────
        } else if (text === "/status") {
            const data = await apiGet("/status");
            await msg.reply(`📊 *Status:*\n\n${data.status}`);

        // ── /anfrage <text> ───────────────────────────────────────────────────
        } else if (text.startsWith("/anfrage ")) {
            const query = text.slice("/anfrage ".length).trim();
            if (!query) {
                await msg.reply("❌ Bitte gib eine Frage an: `/anfrage Deine Frage hier`");
                return;
            }
            await msg.reply("🤔 Frage Claude...");
            const data = await apiPost("/ask-claude", { query });
            if (data.error) {
                await msg.reply(`❌ Fehler: ${data.error}`);
            } else {
                // WhatsApp-Nachrichten sind auf ~65.000 Zeichen begrenzt,
                // aber für große Antworten teilen wir auf.
                const response = data.response;
                const chunks = splitMessage(response, 4000);
                for (const chunk of chunks) {
                    await msg.reply(chunk);
                }
            }

        // ── /shutdown ─────────────────────────────────────────────────────────
        } else if (text === "/shutdown") {
            await msg.reply("⏳ Fahre PC herunter...");
            const data = await apiPost("/shutdown-pc");
            await msg.reply(`✅ ${data.message}`);

        // ── /reset ────────────────────────────────────────────────────────────
        } else if (text === "/reset") {
            const data = await apiPost("/reset-chat");
            await msg.reply(`🔄 ${data.message}`);

        // ── /hilfe ────────────────────────────────────────────────────────────
        } else if (text === "/hilfe" || text === "/help") {
            await msg.reply(helpText());

        // ── Unbekannter Befehl ────────────────────────────────────────────────
        } else if (text.startsWith("/")) {
            await msg.reply(`❓ Unbekannter Befehl. Schreibe */hilfe* für eine Übersicht.`);
        }

    } catch (err) {
        console.error("[Fehler]", err.message);
        await msg.reply(`❌ Fehler bei der Anfrage: ${err.message}`);
    }
});

// ── Polling: Warte bis Claude geöffnet ist ────────────────────────────────────

async function pollUntilReady(msg, maxWaitMs = 4 * 60 * 1000) {
    const start = Date.now();
    const interval = 10000; // alle 10 Sekunden prüfen

    while (Date.now() - start < maxWaitMs) {
        await sleep(interval);
        try {
            const data = await apiGet("/status");
            if (data.status && data.status.includes("ready") ||
                data.status && data.status.includes("Geöffnet")) {
                await msg.reply("✅ *Claude ist geöffnet und bereit!*\n\nDu kannst jetzt Fragen stellen:\n`/anfrage Deine Frage hier`");
                return;
            }
            if (data.status && data.status.includes("error")) {
                await msg.reply(`❌ Fehler beim Hochfahren:\n${data.status}`);
                return;
            }
        } catch (_) {
            // Controller noch nicht erreichbar – weiter warten
        }
    }
    await msg.reply("⚠️ Timeout: PC hat zu lange gebraucht. Prüfe den Status mit `/status`.");
}

// ── Hilfsfunktionen ───────────────────────────────────────────────────────────

function sleep(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
}

function splitMessage(text, maxLen) {
    if (text.length <= maxLen) return [text];
    const chunks = [];
    for (let i = 0; i < text.length; i += maxLen) {
        chunks.push(text.slice(i, i + maxLen));
    }
    return chunks;
}

// ── Start ─────────────────────────────────────────────────────────────────────

console.log("[WhatsApp Bot] Starte...");
console.log(`[WhatsApp Bot] Controller-URL: ${CONTROLLER_URL}`);
client.initialize();
