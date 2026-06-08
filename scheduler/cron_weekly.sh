#!/bin/bash
# scheduler/cron_weekly.sh
# ─────────────────────────
# Entry point for cron on ubuntu-1.
# Activates the venv and runs the nudge cycle.
#
# INSTALL:
#   1. chmod +x scheduler/cron_weekly.sh
#   2. crontab -e
#   Add: 0 9 * * 1 /home/user/nexetra-people/scheduler/cron_weekly.sh
#        ^ runs every Monday at 09:00

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
VENV="$PROJECT_ROOT/venv"
LOG_DIR="$PROJECT_ROOT/logs"

mkdir -p "$LOG_DIR"
RUN_LOG="$LOG_DIR/cron-$(date +%Y%m%d-%H%M%S).log"

{
  echo "=== Nexetra nudge cycle started at $(date) ==="
  echo "Host: $(hostname)"

  if [ ! -d "$VENV" ]; then
    echo "ERROR: venv not found at $VENV. Run: python3 -m venv venv && pip install -r requirements.txt"
    exit 1
  fi

  source "$VENV/bin/activate"
  cd "$PROJECT_ROOT"

  # Pass --send to actually send; remove it to stay in dry-run
  python scheduler/run_nudge_cycle.py --send

  echo "=== Cycle finished at $(date) ==="
} 2>&1 | tee "$RUN_LOG"
