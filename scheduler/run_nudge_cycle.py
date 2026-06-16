"""
scheduler/run_nudge_cycle.py
─────────────────────────────
Main weekly nudge orchestrator. Run this directly or via cron on ubuntu-1.

USAGE:
  python scheduler/run_nudge_cycle.py              # dry-run (default)
  python scheduler/run_nudge_cycle.py --send       # actually send nudges
  python scheduler/run_nudge_cycle.py --person-id person-001 --send  # one person only

CRON (edit with: crontab -e on ubuntu-1):
  0 9 * * 1  cd /home/user/nexetra-people && python scheduler/run_nudge_cycle.py --send >> logs/cron.log 2>&1
"""

import argparse
import json
import logging
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agents.hermes_drafter import draft_nudge
from agents.openclaw_monitor import _already_nudged_today, _overdue_people
from channels.email_sender import send_email_nudge
from channels.whatsapp_sender import send_whatsapp_nudge

CONFIG_PATH = ROOT / "config.yaml"
REGISTRY_PATH = ROOT / "data" / "people" / "registry.json"
LOGS_DIR = ROOT / "logs"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [nudge-cycle] %(levelname)s %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("nudge-cycle")


def _setup_log_file() -> None:
    LOGS_DIR.mkdir(exist_ok=True)
    run_ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    fh = logging.FileHandler(LOGS_DIR / f"run-{run_ts}.log", encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logging.getLogger().addHandler(fh)


def _update_last_nudge(person_id: str, channel: str) -> None:
    registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    today = date.today().isoformat()
    for person in registry["people"]:
        if person["id"] == person_id:
            person["last_nudge_sent"] = today
            person["last_nudge_channel"] = channel
            person["last_contact"] = today   # nudge counts as contact
            break
    REGISTRY_PATH.write_text(json.dumps(registry, indent=2, ensure_ascii=False), encoding="utf-8")


def _status_report(person_id_filter: str | None = None) -> dict:
    cfg = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    overdue = _overdue_people(cfg)

    if person_id_filter:
        overdue = [p for p in overdue if p["id"] == person_id_filter]

    return {
        "status": "ok",
        "project": cfg["project"]["name"],
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "people_count": len(registry.get("people", [])),
        "overdue_count": len(overdue),
        "overdue_people": [
            {
                "id": person["id"],
                "name": person["name"],
                "days_overdue": person.get("_days_overdue"),
                "preferred_channel": person.get("preferred_channel", "email"),
            }
            for person in overdue
        ],
    }


def run_cycle(send: bool = False, person_id_filter: str | None = None) -> int:
    """
    Run one nudge cycle.

    Returns count of nudges sent (or would-send in dry-run).
    """
    cfg = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    overdue = _overdue_people(cfg)

    if person_id_filter:
        overdue = [p for p in overdue if p["id"] == person_id_filter]
        if not overdue:
            log.info("Person '%s' is not overdue or not found.", person_id_filter)
            return 0

    if not overdue:
        log.info("No overdue nudges today. All contacts are up to date.")
        return 0

    log.info("Overdue contacts: %d", len(overdue))
    sent_count = 0

    for person in overdue:
        pid = person["id"]
        name = person["name"]

        # OpenClaw guard: skip if already nudged today
        if _already_nudged_today(pid):
            log.info("  %s — already nudged today, skipping.", name)
            continue

        log.info("  Drafting nudge for %s (%s)…", name, person.get("role", ""))
        draft = draft_nudge(person)
        log.info("  Draft: %s…", draft[:60].replace("\n", " "))

        preferred = person.get("preferred_channel", "email")
        success = False

        if preferred == "whatsapp":
            success = send_whatsapp_nudge(person, draft, dry_run=(not send))
        else:
            success = send_email_nudge(person, draft, dry_run=(not send))

        if success:
            if send:
                _update_last_nudge(pid, preferred)
            sent_count += 1
            log.info("  → %s nudge %s for %s.",
                     preferred, "sent" if send else "dry-run OK", name)
        else:
            log.warning("  → Nudge FAILED for %s.", name)

    log.info("Cycle complete. Nudges %s: %d", "sent" if send else "dry-run", sent_count)
    return sent_count


def main() -> None:
    _setup_log_file()
    parser = argparse.ArgumentParser(description="Run weekly nudge cycle")
    parser.add_argument("--send", action="store_true",
                        help="Actually send messages (default: dry-run)")
    parser.add_argument("--status", action="store_true",
                        help="Print a read-only status summary and exit")
    parser.add_argument("--person-id", help="Limit to a single person by registry ID")
    args = parser.parse_args()

    if args.status:
        print(json.dumps(_status_report(person_id_filter=args.person_id), indent=2))
        sys.exit(0)

    count = run_cycle(send=args.send, person_id_filter=args.person_id)
    sys.exit(0 if count >= 0 else 1)


if __name__ == "__main__":
    main()
