#!/bin/bash
# deploy/ubuntu1_setup.sh
# ────────────────────────
# One-time setup on ubuntu-1 (10.0.0.200).
# Run as the 'user' account.
#
# USAGE:
#   ssh user@10.0.0.200
#   git clone <repo> nexetra-people
#   cd nexetra-people
#   bash deploy/ubuntu1_setup.sh

set -euo pipefail

echo "=== Nexetra People — ubuntu-1 setup ==="
echo "Host: $(hostname)  |  $(date)"

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

# ── 1. System dependencies ──────────────────────────────────────────────────
echo ""
echo "[1/5] Checking system dependencies…"
sudo apt-get update -qq
sudo apt-get install -y python3 python3-venv python3-pip nodejs npm curl git

# ── 2. Python virtual environment ──────────────────────────────────────────
echo ""
echo "[2/5] Setting up Python venv…"
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip -q
pip install -r requirements.txt -q
echo "  Python venv ready at $PROJECT_ROOT/venv"

# ── 3. Baileys WhatsApp bridge ──────────────────────────────────────────────
echo ""
echo "[3/5] Installing Baileys bridge dependencies…"
cd deploy/baileys_bridge
npm install --silent
cd "$PROJECT_ROOT"
echo "  Baileys bridge ready. Start with: node deploy/baileys_bridge/index.js"

# ── 4. Log and data directories ─────────────────────────────────────────────
echo ""
echo "[4/5] Creating directories…"
mkdir -p logs data/threads/pending data/people
touch data/threads/.gitkeep

# ── 5. Cron setup ────────────────────────────────────────────────────────────
echo ""
echo "[5/5] Cron setup…"
chmod +x scheduler/cron_weekly.sh
CRON_LINE="0 9 * * 1 $PROJECT_ROOT/scheduler/cron_weekly.sh"
( crontab -l 2>/dev/null | grep -v "cron_weekly.sh" ; echo "$CRON_LINE" ) | crontab -
echo "  Cron registered: $CRON_LINE"
echo "  Verify with: crontab -l"

echo ""
echo "=== Setup complete ==="
echo ""
echo "Next steps:"
echo "  1. Edit config.yaml — fill in SMTP settings and confirm server IPs."
echo "  2. Set env var:  export NEXETRA_SMTP_PASSWORD='your-app-password'"
echo "  3. Start OpenClaw monitor: python agents/openclaw_monitor.py &"
echo "  4. Start Baileys bridge:   node deploy/baileys_bridge/index.js &"
echo "     Scan QR code once to pair WhatsApp."
echo "  5. Dry-run nudge cycle:    python scheduler/run_nudge_cycle.py"
echo "  6. View dashboard:         python dashboard/report.py --all"
