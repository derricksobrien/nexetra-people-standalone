"""
ingest/zoom_import.py
─────────────────────
Parse a Zoom meeting transcript or chat file and update last_contact dates.

USAGE:
  python ingest/zoom_import.py --file data/threads/zoom_meeting_2026-06-01.txt --person-id person-001

EXPORT INSTRUCTIONS:
  Zoom → Recordings → select meeting → Download → Chat or Transcript
  Copy the file into data/threads/
"""

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "data" / "people" / "registry.json"

# Zoom transcript: "00:01:23   Speaker Name: message"
# Zoom chat:       "HH:MM:SS From Speaker Name To Everyone: message"
# Meeting date is embedded in filename as YYYY-MM-DD or parsed from preamble
_FILENAME_DATE = re.compile(r"(\d{4}-\d{2}-\d{2})")
_PREAMBLE_DATE = re.compile(r"(\w+ \d{1,2},?\s+\d{4})")  # "June 1, 2026"


def _extract_date_from_file(filepath: Path) -> datetime | None:
    # Try filename first
    m = _FILENAME_DATE.search(filepath.name)
    if m:
        try:
            return datetime.strptime(m.group(1), "%Y-%m-%d")
        except ValueError:
            pass

    # Try first few lines of the file
    with open(filepath, encoding="utf-8", errors="replace") as f:
        head = "".join(f.readline() for _ in range(5))
    m = _PREAMBLE_DATE.search(head)
    if m:
        for fmt in ("%B %d, %Y", "%B %d %Y", "%b %d, %Y"):
            try:
                return datetime.strptime(m.group(1).replace(",", "").strip(), fmt.replace(",", ""))
            except ValueError:
                continue
    return None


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
    parser = argparse.ArgumentParser(description="Import Zoom transcript/chat into registry")
    parser.add_argument("--file", required=True, help="Path to Zoom .txt transcript or chat")
    parser.add_argument("--person-id", required=True)
    args = parser.parse_args()

    file_path = Path(args.file)
    if not file_path.exists():
        print(f"ERROR: {file_path} not found", file=sys.stderr)
        sys.exit(1)

    meeting_date = _extract_date_from_file(file_path)
    if meeting_date is None:
        print("WARNING: could not detect meeting date. Include YYYY-MM-DD in the filename.")
        sys.exit(1)

    print(f"Meeting date: {meeting_date.date()}")
    _update_registry(args.person_id, meeting_date)
    print("Registry updated.")


if __name__ == "__main__":
    main()
