"""
ingest/whatsapp_import.py
─────────────────────────
Parse a WhatsApp exported chat .txt file and update last_contact dates
in data/people/registry.json.

USAGE (on ubuntu-1):
  python ingest/whatsapp_import.py --file data/threads/whatsapp_jane.txt --person-id person-001

EXPORT INSTRUCTIONS:
  WhatsApp → chat → three-dot menu → More → Export chat → Without Media
  Copy the resulting .txt file into data/threads/
"""

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "data" / "people" / "registry.json"

# WhatsApp message formats vary by locale — this covers common ones:
# [DD/MM/YYYY, HH:MM:SS] Name: message
# DD/MM/YYYY, HH:MM - Name: message
_DATE_PATTERNS = [
    re.compile(r"^\[?(\d{1,2}[\/\.\-]\d{1,2}[\/\.\-]\d{2,4}),?\s+\d{1,2}:\d{2}(?::\d{2})?"),
]


def _extract_last_date(filepath: Path) -> datetime | None:
    last = None
    with open(filepath, encoding="utf-8", errors="replace") as f:
        for line in f:
            for pattern in _DATE_PATTERNS:
                m = pattern.match(line.strip())
                if m:
                    raw = m.group(1)
                    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%m/%d/%Y", "%m/%d/%y",
                                "%d.%m.%Y", "%d-%m-%Y"):
                        try:
                            last = datetime.strptime(raw, fmt)
                            break
                        except ValueError:
                            continue
    return last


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
        print(f"  ERROR: person-id '{person_id}' not found in registry.", file=sys.stderr)
        sys.exit(1)
    REGISTRY.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Import WhatsApp chat export")
    parser.add_argument("--file", required=True, help="Path to WhatsApp .txt export")
    parser.add_argument("--person-id", required=True, help="Registry ID of the person")
    args = parser.parse_args()

    chat_file = Path(args.file)
    if not chat_file.exists():
        print(f"ERROR: file not found: {chat_file}", file=sys.stderr)
        sys.exit(1)

    last_date = _extract_last_date(chat_file)
    if last_date is None:
        print("WARNING: could not parse any dates from the file. Check export format.")
        sys.exit(1)

    print(f"Last message date detected: {last_date.date()}")
    _update_registry(args.person_id, last_date)
    print("Registry updated.")


if __name__ == "__main__":
    main()
