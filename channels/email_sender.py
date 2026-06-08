"""
channels/email_sender.py
─────────────────────────
Send (or dry-run) an email nudge via SMTP.

Reads SMTP credentials from environment variable NEXETRA_SMTP_PASSWORD.
Never hardcode passwords — set the env var on the server.

  export NEXETRA_SMTP_PASSWORD="your-app-password"
"""

import json
import logging
import os
import smtplib
import ssl
from datetime import datetime, timezone
from email.mime.text import MIMEText
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.yaml"
NUDGE_LOG_PATH = ROOT / "data" / "nudge_log.json"

log = logging.getLogger(__name__)


def send_email_nudge(person: dict, draft: str, dry_run: bool | None = None) -> bool:
    """
    Send `draft` as an email to `person`.

    Parameters
    ----------
    person  : registry entry
    draft   : message body drafted by Hermes
    dry_run : override config dry_run if provided

    Returns True on success (or dry-run), False on error.
    """
    cfg = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    email_cfg = cfg["channels"]["email"]

    use_dry_run = dry_run if dry_run is not None else email_cfg.get("dry_run", True)

    recipients = person.get("contact", {}).get("email", [])
    if not recipients:
        log.warning("No email address for %s — skipping.", person.get("name"))
        return False

    subject = f"Nexetra check-in — {person.get('name', 'hey')}"

    if use_dry_run:
        log.info("[DRY RUN] Would email %s <%s>:\n  Subject: %s\n  Body preview: %s…",
                 person.get("name"), recipients[0], subject, draft[:80])
        _log_nudge(person["id"], "email", draft, dry_run=True)
        return True

    password = os.environ.get(email_cfg["smtp_password_env"])
    if not password:
        log.error("SMTP password env var '%s' is not set.", email_cfg["smtp_password_env"])
        return False

    msg = MIMEText(draft, "plain", "utf-8")
    msg["Subject"] = subject
    msg["From"] = f"{email_cfg['from_name']} <{email_cfg['smtp_user']}>"
    msg["To"] = recipients[0]

    context = ssl.create_default_context()
    try:
        with smtplib.SMTP(email_cfg["smtp_host"], email_cfg["smtp_port"]) as server:
            server.ehlo()
            server.starttls(context=context)
            server.login(email_cfg["smtp_user"], password)
            server.sendmail(email_cfg["smtp_user"], recipients, msg.as_string())
        log.info("Email sent to %s <%s>.", person.get("name"), recipients[0])
        _log_nudge(person["id"], "email", draft)
        return True
    except Exception as exc:
        log.error("Failed to send email to %s: %s", person.get("name"), exc)
        return False


def _log_nudge(person_id: str, channel: str, draft: str, dry_run: bool = False) -> None:
    """Append a nudge record to nudge_log.json."""
    nudge_log = json.loads(NUDGE_LOG_PATH.read_text(encoding="utf-8"))
    nudge_log.append({
        "person_id": person_id,
        "channel": channel,
        "dry_run": dry_run,
        "date": datetime.now(timezone.utc).isoformat(),
        "draft_preview": draft[:200],
    })
    NUDGE_LOG_PATH.write_text(json.dumps(nudge_log, indent=2, ensure_ascii=False), encoding="utf-8")
