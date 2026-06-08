"""
channels/whatsapp_sender.py
────────────────────────────
Send (or dry-run) a WhatsApp nudge via the Baileys bridge running on ubuntu-1.

The bridge (deploy/baileys_bridge/index.js) exposes a simple REST endpoint:
  POST /send  { "to": "+441234567890", "message": "..." }

Run the bridge first:
  cd deploy/baileys_bridge && node index.js
"""

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

import httpx
import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.yaml"
NUDGE_LOG_PATH = ROOT / "data" / "nudge_log.json"

log = logging.getLogger(__name__)


def send_whatsapp_nudge(person: dict, draft: str, dry_run: bool | None = None) -> bool:
    """
    Send `draft` as a WhatsApp message to `person` via the Baileys bridge.

    Returns True on success (or dry-run), False on error.
    """
    cfg = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    wa_cfg = cfg["channels"]["whatsapp"]
    bridge_url = wa_cfg["bridge_url"]

    use_dry_run = dry_run if dry_run is not None else wa_cfg.get("dry_run", True)

    number = person.get("contact", {}).get("whatsapp", "")
    if not number:
        log.warning("No WhatsApp number for %s — skipping.", person.get("name"))
        return False

    if use_dry_run:
        log.info("[DRY RUN] Would WhatsApp %s (%s):\n  %s…",
                 person.get("name"), number, draft[:80])
        _log_nudge(person["id"], "whatsapp", draft, dry_run=True)
        return True

    try:
        bridge_api_key = os.environ.get("NEXETRA_BRIDGE_API_KEY")
        headers = {"x-api-key": bridge_api_key} if bridge_api_key else None
        resp = httpx.post(
            f"{bridge_url}/send",
            json={"to": number, "message": draft},
            headers=headers,
            timeout=15.0,
        )
        resp.raise_for_status()
        log.info("WhatsApp sent to %s (%s).", person.get("name"), number)
        _log_nudge(person["id"], "whatsapp", draft)
        return True
    except httpx.ConnectError:
        log.error("Cannot reach Baileys bridge at %s. Is it running?", bridge_url)
        return False
    except Exception as exc:
        log.error("WhatsApp send failed for %s: %s", person.get("name"), exc)
        return False


def _log_nudge(person_id: str, channel: str, draft: str, dry_run: bool = False) -> None:
    nudge_log = json.loads(NUDGE_LOG_PATH.read_text(encoding="utf-8"))
    nudge_log.append({
        "person_id": person_id,
        "channel": channel,
        "dry_run": dry_run,
        "date": datetime.now(timezone.utc).isoformat(),
        "draft_preview": draft[:200],
    })
    NUDGE_LOG_PATH.write_text(json.dumps(nudge_log, indent=2, ensure_ascii=False), encoding="utf-8")
