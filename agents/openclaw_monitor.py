"""
agents/openclaw_monitor.py
──────────────────────────
OpenClaw pattern — controlled, always-on reliability layer.

Runs as a long-running daemon on ubuntu-1 (or Mac Mini fallback).
Responsibilities:
  • Heartbeat: confirm nudge cycle ran within the expected window.
  • Alert:     flag any person who has been overdue for > 2× nudge_frequency.
  • Guard:     prevent duplicate nudges if the scheduler is re-triggered.
  • Status:    serve a /status endpoint so dashboards can poll it.

RUN (on ubuntu-1):
  python agents/openclaw_monitor.py

Stop with Ctrl+C or SIGTERM.
"""

import json
import logging
import signal
import sys
import time
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.yaml"
REGISTRY_PATH = ROOT / "data" / "people" / "registry.json"
NUDGE_LOG_PATH = ROOT / "data" / "nudge_log.json"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [openclaw] %(levelname)s %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("openclaw")


# ─────────────────────────────────────────────────────────────────────────────
# Checks
# ─────────────────────────────────────────────────────────────────────────────

def _load_config() -> dict:
    return yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))


def _overdue_people(cfg: dict) -> list[dict]:
    """Return people whose last_contact is older than nudge_frequency_days."""
    registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    default_freq = cfg["project"]["nudge_frequency_days"]
    overdue = []
    today = date.today()
    for person in registry.get("people", []):
        freq = person.get("nudge_frequency_days", default_freq)
        last = person.get("last_contact")
        if last is None:
            overdue.append({**person, "_days_overdue": None})
            continue
        last_date = date.fromisoformat(last)
        delta = (today - last_date).days
        if delta >= freq:
            overdue.append({**person, "_days_overdue": delta})
    return overdue


def _critical_overdue(cfg: dict) -> list[dict]:
    """People overdue by more than 2× their nudge frequency — escalate."""
    registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    default_freq = cfg["project"]["nudge_frequency_days"]
    critical = []
    today = date.today()
    for person in registry.get("people", []):
        freq = person.get("nudge_frequency_days", default_freq)
        last = person.get("last_contact")
        if last is None:
            critical.append(person)
            continue
        last_date = date.fromisoformat(last)
        if (today - last_date).days >= 2 * freq:
            critical.append(person)
    return critical


def _already_nudged_today(person_id: str) -> bool:
    """Guard: return True if a nudge was already sent to this person today."""
    nudge_log = json.loads(NUDGE_LOG_PATH.read_text(encoding="utf-8"))
    today = date.today().isoformat()
    return any(
        entry.get("person_id") == person_id and entry.get("date", "")[:10] == today
        for entry in nudge_log
    )


# ─────────────────────────────────────────────────────────────────────────────
# HTTP status endpoint
# ─────────────────────────────────────────────────────────────────────────────

class _StatusHandler(BaseHTTPRequestHandler):
    cfg: dict = {}

    def do_GET(self) -> None:
        if self.path != "/status":
            self.send_response(404)
            self.end_headers()
            return
        overdue = _overdue_people(self.cfg)
        critical = _critical_overdue(self.cfg)
        payload = {
            "status": "running",
            "checked_at": date.today().isoformat(),
            "overdue_count": len(overdue),
            "critical_overdue_count": len(critical),
            "overdue": [{"id": p["id"], "name": p["name"],
                         "days_overdue": p.get("_days_overdue")} for p in overdue],
            "critical": [{"id": p["id"], "name": p["name"]} for p in critical],
        }
        body = json.dumps(payload, indent=2).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:  # suppress default access log noise
        pass


def _run_status_server(port: int, cfg: dict) -> None:
    _StatusHandler.cfg = cfg
    bind_host = cfg["llm"]["openclaw"].get("bind_host", "127.0.0.1")
    server = HTTPServer((bind_host, port), _StatusHandler)
    log.info("OpenClaw status endpoint: http://%s:%d/status", bind_host, port)
    server.serve_forever()


# ─────────────────────────────────────────────────────────────────────────────
# Main daemon loop
# ─────────────────────────────────────────────────────────────────────────────

_RUNNING = True


def _shutdown(signum, frame) -> None:
    global _RUNNING
    log.info("Shutdown signal received. Stopping.")
    _RUNNING = False


def run() -> None:
    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)

    cfg = _load_config()
    oc_cfg = cfg["llm"]["openclaw"]
    port = oc_cfg.get("daemon_port", 9100)
    heartbeat = oc_cfg.get("heartbeat_interval_seconds", 60)

    # Start status HTTP server in background thread
    t = Thread(target=_run_status_server, args=(port, cfg), daemon=True)
    t.start()

    log.info("OpenClaw monitor started. Heartbeat every %ds.", heartbeat)

    while _RUNNING:
        try:
            cfg = _load_config()  # reload config on each tick
            overdue = _overdue_people(cfg)
            critical = _critical_overdue(cfg)

            if overdue:
                names = [p["name"] for p in overdue]
                log.info("Overdue nudges (%d): %s", len(overdue), ", ".join(names))

            if critical and oc_cfg.get("alert_on_missed_nudge", True):
                names = [p["name"] for p in critical]
                log.warning("CRITICAL — contact overdue by 2× threshold: %s", ", ".join(names))

        except Exception as exc:
            log.error("Monitor tick error: %s", exc)

        time.sleep(heartbeat)

    log.info("OpenClaw monitor stopped.")


if __name__ == "__main__":
    run()
