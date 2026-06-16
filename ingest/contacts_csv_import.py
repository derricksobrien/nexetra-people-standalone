"""
ingest/contacts_csv_import.py
─────────────────────────────
Import people/contact records from CSV files into data/people/registry.json.

Default behavior is dry-run. Use --apply to write changes.

USAGE:
  python ingest/contacts_csv_import.py
  python ingest/contacts_csv_import.py --source-dir nexetrapeopledata --apply
"""

import argparse
import csv
import json
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SOURCE_DIR = ROOT / "nexetrapeopledata"
DEFAULT_REGISTRY = ROOT / "data" / "people" / "registry.json"


def _norm_text(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").strip())


def _slugify(value: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", _norm_text(value).lower()).strip("-")
    return base or "unknown"


def _canonical_name(value: str) -> str:
    # Normalize aliases like "Kimberly Pruitt (Kim)" -> "kimberly pruitt"
    cleaned = re.sub(r"\([^)]*\)", "", value or "")
    cleaned = re.sub(r"[^a-zA-Z0-9\s]", " ", cleaned)
    return _norm_text(cleaned).lower()


def _split_capabilities(raw: str) -> list[str]:
    text = _norm_text(raw)
    if not text:
        return []
    parts = [p.strip() for p in re.split(r",|;|\|", text) if p.strip()]
    dedup = []
    seen = set()
    for part in parts:
        key = part.lower()
        if key in seen:
            continue
        seen.add(key)
        dedup.append(part)
    return dedup


def _extract_emails(raw: str) -> list[str]:
    if not raw:
        return []
    emails = re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", raw)
    dedup = []
    seen = set()
    for email in emails:
        key = email.lower()
        if key in seen:
            continue
        seen.add(key)
        dedup.append(email)
    return dedup


def _extract_whatsapp(raw: str) -> str:
    if not raw:
        return ""
    m = re.search(r"\+\d[\d\s\-()]{6,}\d", raw)
    if not m:
        return ""
    return re.sub(r"\s+", "", m.group(0))


def _preferred_channel(raw: str) -> str:
    value = (raw or "").lower()
    if "whatsapp" in value:
        return "whatsapp"
    if "zoom" in value and "email" not in value:
        return "zoom"
    return "email"


def _pick(row: dict, *names: str) -> str:
    lower_map = {k.lower(): v for k, v in row.items()}
    for name in names:
        if name.lower() in lower_map:
            return _norm_text(lower_map[name.lower()])
    return ""


def _record_from_row(row: dict) -> dict | None:
    name = _pick(row, "Full Name", "Name")
    if not name:
        return None

    email_text = _pick(row, "Email", "Contact", "Contact Info / Handle")
    comms = _pick(row, "Comms Channel")
    notes = _pick(row, "Notes")
    role = _pick(row, "Role / Title", "Role") or "Collaborator"
    skillsets = _pick(row, "Skillsets", "Skillset(s)")
    contribution = _pick(row, "Nexetra Connection")

    emails = _extract_emails(email_text)
    whatsapp = _extract_whatsapp(email_text)

    record = {
        "id": f"person-{_slugify(name)}",
        "name": name,
        "role": role,
        "capabilities": _split_capabilities(skillsets),
        "project_contribution": contribution or "Imported from CSV source.",
        "contact": {
            "email": emails,
            "whatsapp": whatsapp,
            "zoom": "",
        },
        "preferred_channel": _preferred_channel(comms),
        "nudge_frequency_days": 7,
        "last_contact": None,
        "last_nudge_sent": None,
        "last_nudge_channel": None,
        "tags": ["imported-csv"],
        "notes": notes,
    }

    has_direct_contact = bool(emails or whatsapp)
    if not has_direct_contact:
        record["tags"].append("incomplete-contact")

    return record


def _merge_person(existing: dict, incoming: dict) -> tuple[dict, bool]:
    changed = False

    for key in ("role", "project_contribution", "preferred_channel"):
        if (not existing.get(key)) and incoming.get(key):
            existing[key] = incoming[key]
            changed = True

    if incoming.get("capabilities"):
        caps = existing.get("capabilities", [])
        cap_seen = {c.lower() for c in caps}
        for cap in incoming["capabilities"]:
            if cap.lower() not in cap_seen:
                caps.append(cap)
                cap_seen.add(cap.lower())
                changed = True
        existing["capabilities"] = caps

    existing_contact = existing.setdefault("contact", {"email": [], "whatsapp": "", "zoom": ""})
    existing_emails = existing_contact.setdefault("email", [])
    email_seen = {e.lower() for e in existing_emails}
    for email in incoming.get("contact", {}).get("email", []):
        if email.lower() not in email_seen:
            existing_emails.append(email)
            email_seen.add(email.lower())
            changed = True

    if not existing_contact.get("whatsapp") and incoming.get("contact", {}).get("whatsapp"):
        existing_contact["whatsapp"] = incoming["contact"]["whatsapp"]
        changed = True

    if not existing_contact.get("zoom") and incoming.get("contact", {}).get("zoom"):
        existing_contact["zoom"] = incoming["contact"]["zoom"]
        changed = True

    incoming_notes = incoming.get("notes", "")
    if incoming_notes:
        existing_notes = existing.get("notes", "")
        if incoming_notes not in existing_notes:
            existing["notes"] = (existing_notes + " | " + incoming_notes).strip(" |")
            changed = True

    tags = existing.setdefault("tags", [])
    tag_seen = {t.lower() for t in tags}
    for tag in incoming.get("tags", []):
        if tag.lower() not in tag_seen:
            tags.append(tag)
            tag_seen.add(tag.lower())
            changed = True

    return existing, changed


def _load_registry(registry_path: Path) -> dict:
    if not registry_path.exists():
        raise FileNotFoundError(f"Registry not found: {registry_path}")
    return json.loads(registry_path.read_text(encoding="utf-8"))


def _iter_csv_rows(source_dir: Path):
    for csv_path in sorted(source_dir.glob("*.csv")):
        with open(csv_path, encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                yield csv_path, row


def run_import(source_dir: Path, registry_path: Path, apply: bool) -> int:
    registry = _load_registry(registry_path)
    people = registry.setdefault("people", [])

    by_id = {p.get("id"): p for p in people}
    by_name = {_norm_text(p.get("name", "")).lower(): p for p in people}
    by_canonical_name = {_canonical_name(p.get("name", "")): p for p in people}
    by_email = {}
    for person in people:
        for email in person.get("contact", {}).get("email", []):
            by_email[email.lower()] = person

    created = 0
    updated = 0
    skipped = 0

    for csv_path, row in _iter_csv_rows(source_dir):
        incoming = _record_from_row(row)
        if incoming is None:
            skipped += 1
            continue

        existing = by_id.get(incoming["id"]) or by_name.get(_norm_text(incoming["name"]).lower())
        if existing is None:
            existing = by_canonical_name.get(_canonical_name(incoming["name"]))
        if existing is None:
            for email in incoming.get("contact", {}).get("email", []):
                existing = by_email.get(email.lower())
                if existing is not None:
                    break
        if existing is None:
            people.append(incoming)
            by_id[incoming["id"]] = incoming
            by_name[_norm_text(incoming["name"]).lower()] = incoming
            by_canonical_name[_canonical_name(incoming["name"])] = incoming
            for email in incoming.get("contact", {}).get("email", []):
                by_email[email.lower()] = incoming
            created += 1
            print(f"CREATE {incoming['name']} ({csv_path.name})")
        else:
            _, changed = _merge_person(existing, incoming)
            if changed:
                for email in existing.get("contact", {}).get("email", []):
                    by_email[email.lower()] = existing
                updated += 1
                print(f"UPDATE {existing.get('name')} ({csv_path.name})")
            else:
                skipped += 1

    print("\nSummary")
    print(f"  created: {created}")
    print(f"  updated: {updated}")
    print(f"  skipped: {skipped}")

    if apply:
        registry_path.write_text(json.dumps(registry, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\nApplied changes to: {registry_path}")
    else:
        print("\nDry-run only. Re-run with --apply to write changes.")

    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Import people from CSV files into registry.json")
    parser.add_argument("--source-dir", default=str(DEFAULT_SOURCE_DIR), help="Directory containing CSV files")
    parser.add_argument("--registry", default=str(DEFAULT_REGISTRY), help="Path to registry.json")
    parser.add_argument("--apply", action="store_true", help="Write changes to registry.json")
    args = parser.parse_args()

    source_dir = Path(args.source_dir)
    registry_path = Path(args.registry)

    if not source_dir.is_dir():
        print(f"ERROR: source-dir is not a directory: {source_dir}", file=sys.stderr)
        sys.exit(1)

    sys.exit(run_import(source_dir, registry_path, apply=args.apply))


if __name__ == "__main__":
    main()
