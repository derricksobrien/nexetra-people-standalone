"""
ingest/email_import.py
──────────────────────
Parse an MBOX file or a folder of .eml files and update last_contact dates
in data/people/registry.json.

USAGE (on ubuntu-1):
  # From an mbox export (Gmail Takeout, Thunderbird, etc.):
  python ingest/email_import.py --mbox data/threads/jane_thread.mbox --person-id person-001

  # From a folder of individual .eml files:
  python ingest/email_import.py --eml-dir data/threads/jane_emails/ --person-id person-001

GMAIL EXPORT:
  Google Takeout → select Mail → choose label → export .mbox
  Copy the .mbox into data/threads/
"""

import argparse
import json
import mailbox
import sys
from datetime import datetime
from email import policy
from email.parser import BytesParser
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "data" / "people" / "registry.json"


def _date_from_message(msg) -> datetime | None:
    raw = msg.get("Date", "")
    if not raw:
        return None
    try:
        return parsedate_to_datetime(raw)
    except Exception:
        return None


def _latest_from_mbox(mbox_path: Path) -> datetime | None:
    mbox = mailbox.mbox(str(mbox_path))
    latest = None
    for msg in mbox:
        dt = _date_from_message(msg)
        if dt:
            if latest is None or dt.timestamp() > latest.timestamp():
                latest = dt
    return latest


def _latest_from_eml_dir(eml_dir: Path) -> datetime | None:
    latest = None
    parser = BytesParser(policy=policy.default)
    for eml in eml_dir.glob("*.eml"):
        with open(eml, "rb") as f:
            msg = parser.parse(f)
        dt = _date_from_message(msg)
        if dt and (latest is None or dt.timestamp() > latest.timestamp()):
            latest = dt
    return latest


def _update_registry(person_id: str, last_contact: datetime) -> None:
    data = json.loads(REGISTRY.read_text(encoding="utf-8"))
    matched = False
    for person in data["people"]:
        if person["id"] == person_id:
            existing = person.get("last_contact")
            new_val = last_contact.date().isoformat()
            if not existing or new_val > existing:
                person["last_contact"] = new_val
                print(f"  Updated {person['name']} last_contact → {new_val}")
            else:
                print(f"  {person['name']} already has newer last_contact ({existing}), skipping.")
            matched = True
            break
    if not matched:
        print(f"  ERROR: person-id '{person_id}' not found.", file=sys.stderr)
        sys.exit(1)
    REGISTRY.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Import email thread into registry")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--mbox", help="Path to .mbox file")
    source.add_argument("--eml-dir", help="Directory containing .eml files")
    parser.add_argument("--person-id", required=True)
    args = parser.parse_args()

    if args.mbox:
        path = Path(args.mbox)
        if not path.exists():
            print(f"ERROR: {path} not found", file=sys.stderr)
            sys.exit(1)
        latest = _latest_from_mbox(path)
    else:
        path = Path(args.eml_dir)
        if not path.is_dir():
            print(f"ERROR: {path} is not a directory", file=sys.stderr)
            sys.exit(1)
        latest = _latest_from_eml_dir(path)

    if latest is None:
        print("WARNING: no valid message dates found.", file=sys.stderr)
        sys.exit(1)

    print(f"Latest email date: {latest.date()}")
    _update_registry(args.person_id, latest)
    print("Registry updated.")


if __name__ == "__main__":
    main()
