/**
 * deploy/baileys_bridge/index.js
 * ───────────────────────────────
 * Lightweight WhatsApp REST bridge using Baileys.
 * Exposes: POST /send  { "to": "+441234567890", "message": "..." }
 *          GET  /status
 *
 * FIRST RUN: scan the QR code printed in the terminal with WhatsApp on your phone.
 * Session is saved to ./auth_info_baileys/ — subsequent starts don't need QR.
 *
 * RUN:
 *   cd deploy/baileys_bridge
 *   npm install
 *   node index.js
 */

const {
  default: makeWASocket,
  useMultiFileAuthState,
  DisconnectReason,
  makeInMemoryStore,
} = require("@whiskeysockets/baileys");
const express = require("express");
const qrcode = require("qrcode-terminal");
const pino = require("pino");

const PORT = process.env.BRIDGE_PORT || 3000;
const HOST = process.env.BRIDGE_HOST || "127.0.0.1";
const BRIDGE_API_KEY = process.env.NEXETRA_BRIDGE_API_KEY || "";
const AUTH_DIR = "./auth_info_baileys";

const logger = pino({ level: "warn" });
const app = express();
app.use(express.json());

let sock = null;
let isReady = false;

function isAuthorized(req) {
  if (!BRIDGE_API_KEY) {
    return true;
  }
  return req.get("x-api-key") === BRIDGE_API_KEY;
}

// ── WhatsApp connection ─────────────────────────────────────────────────────
async function connectToWhatsApp() {
  const { state, saveCreds } = await useMultiFileAuthState(AUTH_DIR);

  sock = makeWASocket({
    auth: state,
    logger,
    printQRInTerminal: false,  // we handle QR manually below
  });

  sock.ev.on("connection.update", ({ connection, lastDisconnect, qr }) => {
    if (qr) {
      console.log("\nScan this QR code with WhatsApp on your phone:\n");
      qrcode.generate(qr, { small: true });
    }
    if (connection === "open") {
      console.log("[baileys] WhatsApp connected.");
      isReady = true;
    }
    if (connection === "close") {
      isReady = false;
      const code = lastDisconnect?.error?.output?.statusCode;
      const shouldReconnect = code !== DisconnectReason.loggedOut;
      console.log(`[baileys] Connection closed (code ${code}). Reconnect: ${shouldReconnect}`);
      if (shouldReconnect) {
        setTimeout(connectToWhatsApp, 5000);
      }
    }
  });

  sock.ev.on("creds.update", saveCreds);
}

// ── REST endpoints ──────────────────────────────────────────────────────────
app.get("/status", (req, res) => {
  res.json({ ready: isReady, bridge: "nexetra-baileys" });
});

app.post("/send", async (req, res) => {
  if (!isAuthorized(req)) {
    return res.status(401).json({ error: "unauthorized" });
  }

  const { to, message } = req.body || {};
  if (!to || !message) {
    return res.status(400).json({ error: "to and message are required" });
  }
  if (!isReady) {
    return res.status(503).json({ error: "WhatsApp not connected yet" });
  }

  // Normalise number: strip spaces, ensure @s.whatsapp.net suffix
  const jid = to.replace(/\s+/g, "").replace(/\+/, "") + "@s.whatsapp.net";

  try {
    await sock.sendMessage(jid, { text: message });
    console.log(`[baileys] Sent to ${to}: ${message.slice(0, 60)}…`);
    res.json({ ok: true, to });
  } catch (err) {
    console.error(`[baileys] Send failed to ${to}:`, err.message);
    res.status(500).json({ error: err.message });
  }
});

// ── Start ────────────────────────────────────────────────────────────────────
connectToWhatsApp().catch((err) => {
  console.error("[baileys] Fatal error:", err);
  process.exit(1);
});

app.listen(PORT, HOST, () => {
  console.log(`[baileys] Bridge listening on http://${HOST}:${PORT}`);
  console.log("[baileys] Waiting for WhatsApp connection…");
});
