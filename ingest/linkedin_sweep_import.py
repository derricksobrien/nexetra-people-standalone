"""
ingest/linkedin_sweep_import.py
--------------------------------
Sweep a LinkedIn data export folder to find frequent collaborators by category
and merge them into data/people/registry.json.

Default behavior is dry-run. Use --apply to write changes.

USAGE:
    # Nexetra/network category (default)
    python ingest/linkedin_sweep_import.py
    python ingest/linkedin_sweep_import.py --apply

    # Generic business category (Built Margins / Exhale / contract-growth context)
    python ingest/linkedin_sweep_import.py --category generic-business
    python ingest/linkedin_sweep_import.py --category generic-business --apply
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SOURCE_DIR = ROOT / "Complete_LinkedInDataExport_06-10-2026.zip"
DEFAULT_REGISTRY = ROOT / "data" / "people" / "registry.json"

# Keep these narrow to reduce noise.
CATEGORY_PROFILES = {
    "nexetra": {
        "topic_re": re.compile(
            r"\b(nexetra|kyptronix|network(?:ing|ed|s)?|remote\s+lab|workstation(?:s)?)\b",
            re.IGNORECASE,
        ),
        "skill_re": re.compile(
            r"\b(ai|machine learning|azure|copilot|network|cloud|python|llm|automation)\b",
            re.IGNORECASE,
        ),
        "capabilities": ["Networking", "Nexetra collaboration"],
        "project_label": "Nexetra/network-related activity",
        "message_note": "LinkedIn message mentions Nexetra/network topics",
        "invite_note": "LinkedIn invitation text includes Nexetra/network context",
        "recommendation_note": "Nexetra/network-related recommendation context",
        "tags": ["linkedin-sweep", "nexetra-category", "imported-2026-06-10"],
    },
    "generic-business": {
        "topic_re": re.compile(
            r"\b(built\s*margins?|exhale|startup|contract\s+work|consult(?:ing|ation)?|"
            r"client\s+base|customers?|lead\s+conversion|growth\s+platform|"
            r"business\s+acquisition|franchise\s+opportunit(?:y|ies))\b",
            re.IGNORECASE,
        ),
        "skill_re": re.compile(
            r"\b(marketing|sales|strategy|consulting|business\s+development|growth|"
            r"seo|operations|recruiting)\b",
            re.IGNORECASE,
        ),
        "capabilities": ["Business collaboration", "Growth strategy"],
        "project_label": "generic business collaboration activity",
        "message_note": "LinkedIn message mentions generic business topics",
        "invite_note": "LinkedIn invitation text includes generic business context",
        "recommendation_note": "generic business recommendation context",
        "tags": ["linkedin-sweep", "generic-business", "imported-2026-06-10"],
    },
}

IGNORE_NAME_RE = re.compile(r"^(linkedin member|linkedin marketing solutions|lenovo)$", re.IGNORECASE)


def _norm(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").strip())


def _canonical_name(value: str) -> str:
    cleaned = re.sub(r"\([^)]*\)", "", value or "")
    cleaned = re.sub(r"[^a-zA-Z0-9\s'\-.]", " ", cleaned)
    return _norm(cleaned).lower()


def _display_name(value: str) -> str:
    text = _norm(value)
    text = re.sub(r"[^\w\s'\-.]", "", text, flags=re.UNICODE)
    return _norm(text)


def _slugify(value: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", _canonical_name(value)).strip("-")
    return base or "unknown"


def _pick_counterparty(frm: str, to: str, me_canonical: str) -> str:
    frm = _norm(frm)
    to = _norm(to)
    recipients = [x.strip() for x in re.split(r"[;,|]", to) if x.strip()]

    if frm and _canonical_name(frm) != me_canonical:
        return frm
    for rec in recipients:
        if _canonical_name(rec) != me_canonical:
            return rec
    return recipients[0] if recipients else ""


def _load_connections(path: Path) -> dict[str, dict]:
    """
    LinkedIn exports include a notes preamble before the CSV header.
    Parse rows after the real header line.
    """
    if not path.exists():
        return {}

    lines = path.read_text(encoding="utf-8-sig", errors="ignore").splitlines()
    header_idx = None
    for i, line in enumerate(lines):
        if line.startswith("First Name,Last Name,URL,Email Address,Company,Position,Connected On"):
            header_idx = i
            break

    if header_idx is None:
        return {}

    payload = "\n".join(lines[header_idx:])
    rows = csv.DictReader(payload.splitlines())

    out: dict[str, dict] = {}
    for row in rows:
        first = _norm(row.get("First Name", ""))
        last = _norm(row.get("Last Name", ""))
        full = _norm(f"{first} {last}")
        if not full:
            continue
        key = _canonical_name(full)
        if not key:
            continue
        out[key] = {
            "name": full,
            "url": _norm(row.get("URL", "")),
            "email": _norm(row.get("Email Address", "")),
            "company": _norm(row.get("Company", "")),
            "position": _norm(row.get("Position", "")),
        }

    return out


def _load_registry(path: Path) -> dict:
    if not path.exists():
        raise FileNotFoundError(f"Registry not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _merge_person(existing: dict, incoming: dict) -> tuple[dict, bool]:
    changed = False

    if (not existing.get("role")) and incoming.get("role"):
        existing["role"] = incoming["role"]
        changed = True

    if (not existing.get("project_contribution")) and incoming.get("project_contribution"):
        existing["project_contribution"] = incoming["project_contribution"]
        changed = True

    contact = existing.setdefault("contact", {"email": [], "whatsapp": "", "zoom": ""})
    existing_emails = contact.setdefault("email", [])
    seen_email = {x.lower() for x in existing_emails}
    for email in incoming.get("contact", {}).get("email", []):
        if email.lower() not in seen_email:
            existing_emails.append(email)
            seen_email.add(email.lower())
            changed = True

    tags = existing.setdefault("tags", [])
    seen_tags = {t.lower() for t in tags}
    for tag in incoming.get("tags", []):
        if tag.lower() not in seen_tags:
            tags.append(tag)
            seen_tags.add(tag.lower())
            changed = True

    incoming_notes = incoming.get("notes", "")
    if incoming_notes:
        existing_notes = existing.get("notes", "")
        if incoming_notes not in existing_notes:
            existing["notes"] = (existing_notes + " | " + incoming_notes).strip(" |")
            changed = True

    return existing, changed


def run_sweep(
    source_dir: Path,
    registry_path: Path,
    min_score: float,
    category: str,
    apply: bool,
    tag_group: str | None = None,
) -> int:
    registry = _load_registry(registry_path)
    people = registry.setdefault("people", [])

    profile = CATEGORY_PROFILES[category]
    run_tags = list(profile["tags"])
    if tag_group and tag_group.lower() not in {t.lower() for t in run_tags}:
        run_tags.append(tag_group)
    topic_re = profile["topic_re"]
    skill_re = profile["skill_re"]

    me = "derrick so'brien"
    me_canonical = _canonical_name(me)

    scores: dict[str, float] = defaultdict(float)
    evidence: dict[str, list[str]] = defaultdict(list)

    def note(name: str, reason: str) -> None:
        if len(evidence[name]) < 3 and reason not in evidence[name]:
            evidence[name].append(reason)

    # 1) Message signal (weight 1 per topic match row).
    msg_path = source_dir / "messages.csv"
    if msg_path.exists():
        with msg_path.open("r", encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                text = " ".join([
                    row.get("SUBJECT", "") or "",
                    row.get("CONTENT", "") or "",
                    row.get("CONVERSATION TITLE", "") or "",
                ])
                if not topic_re.search(text):
                    continue
                who = _pick_counterparty(row.get("FROM", "") or "", row.get("TO", "") or "", me_canonical)
                who = _display_name(who)
                if not who:
                    continue
                scores[who] += 1.0
                note(who, profile["message_note"])

    # 2) Invitation message signal (weight 2).
    inv_path = source_dir / "Invitations.csv"
    if inv_path.exists():
        with inv_path.open("r", encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                msg = row.get("Message", "") or ""
                if not topic_re.search(msg):
                    continue
                frm = _norm(row.get("From", ""))
                to = _norm(row.get("To", ""))
                who = to if _canonical_name(frm) == me_canonical else frm
                who = _display_name(who)
                if not who:
                    continue
                scores[who] += 2.0
                note(who, profile["invite_note"])

    # 3) Recommendations with topic mentions (higher confidence).
    for file_name, weight in (("Recommendations_Received.csv", 3.0), ("Recommendations_Given.csv", 2.5)):
        rec_path = source_dir / file_name
        if not rec_path.exists():
            continue
        with rec_path.open("r", encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                text = " ".join([
                    row.get("Text", "") or "",
                    row.get("Company", "") or "",
                    row.get("Job Title", "") or "",
                ])
                if not topic_re.search(text):
                    continue
                who = _display_name(
                    _norm(
                        f"{row.get('First Name', '') or ''} {row.get('Last Name', '') or ''}"
                    )
                )
                if not who:
                    continue
                scores[who] += weight
                note(who, f"{file_name} includes {profile['recommendation_note']}")

    # 4) Endorsements with relevant skills (small weight).
    for file_name, first_col, last_col, weight in (
        ("Endorsement_Given_Info.csv", "Endorsee First Name", "Endorsee Last Name", 0.2),
        ("Endorsement_Received_Info.csv", "Endorser First Name", "Endorser Last Name", 0.3),
    ):
        end_path = source_dir / file_name
        if not end_path.exists():
            continue
        with end_path.open("r", encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                skill = row.get("Skill Name", "") or ""
                if not skill_re.search(skill):
                    continue
                who = _display_name(
                    _norm(f"{row.get(first_col, '') or ''} {row.get(last_col, '') or ''}")
                )
                if not who:
                    continue
                scores[who] += weight

    connections = _load_connections(source_dir / "Connections.csv")

    by_id = {p.get("id"): p for p in people}
    by_name = {_canonical_name(p.get("name", "")): p for p in people}
    by_email = {}
    for person in people:
        for email in person.get("contact", {}).get("email", []):
            by_email[email.lower()] = person

    created = 0
    updated = 0

    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)

    for raw_name, score in ranked:
        name = _display_name(raw_name)
        if score < min_score:
            continue
        if not name or IGNORE_NAME_RE.match(name):
            continue

        conn = connections.get(_canonical_name(name), {})
        email = conn.get("email", "")
        role = conn.get("position", "") or "LinkedIn collaborator"

        incoming = {
            "id": f"person-{_slugify(name)}",
            "name": name,
            "role": role,
            "capabilities": profile["capabilities"],
            "project_contribution": f"LinkedIn sweep ({category}): scored {score:.1f} from {profile['project_label']}.",
            "contact": {
                "email": [email] if email else [],
                "whatsapp": "",
                "zoom": "",
            },
            "preferred_channel": "email",
            "nudge_frequency_days": 7,
            "last_contact": None,
            "last_nudge_sent": None,
            "last_nudge_channel": None,
            "tags": run_tags,
            "notes": " | ".join(filter(None, [
                f"Evidence: {', '.join(evidence.get(raw_name, []))}" if evidence.get(raw_name) else "",
                f"LinkedIn: {conn.get('url', '')}" if conn.get("url") else "",
                f"Company: {conn.get('company', '')}" if conn.get("company") else "",
            ])),
        }

        existing = by_id.get(incoming["id"]) or by_name.get(_canonical_name(incoming["name"]))
        if existing is None and incoming["contact"]["email"]:
            existing = by_email.get(incoming["contact"]["email"][0].lower())

        if existing is None:
            people.append(incoming)
            by_id[incoming["id"]] = incoming
            by_name[_canonical_name(incoming["name"])] = incoming
            for e in incoming["contact"]["email"]:
                by_email[e.lower()] = incoming
            created += 1
            print(f"CREATE {incoming['name']} score={score:.1f}")
        else:
            _, changed = _merge_person(existing, incoming)
            if changed:
                for e in existing.get("contact", {}).get("email", []):
                    by_email[e.lower()] = existing
                updated += 1
                print(f"UPDATE {existing.get('name')} score={score:.1f}")

    print("\nSummary")
    print(f"  category: {category}")
    print(f"  min_score: {min_score}")
    if tag_group:
        print(f"  tag_group: {tag_group}")
    print(f"  created: {created}")
    print(f"  updated: {updated}")

    if apply:
        registry_path.write_text(json.dumps(registry, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\nApplied changes to: {registry_path}")
    else:
        print("\nDry-run only. Re-run with --apply to write changes.")

    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Sweep LinkedIn export for collaborators by category")
    parser.add_argument("--source-dir", default=str(DEFAULT_SOURCE_DIR), help="LinkedIn export directory")
    parser.add_argument("--registry", default=str(DEFAULT_REGISTRY), help="Path to registry.json")
    parser.add_argument(
        "--category",
        choices=sorted(CATEGORY_PROFILES.keys()),
        default="nexetra",
        help="Collaboration category to sweep for",
    )
    parser.add_argument("--min-score", type=float, default=4.0, help="Minimum score required for import")
    parser.add_argument(
        "--tag-group",
        default="",
        help="Optional additional tag to mark this sweep run (for cohort grouping)",
    )
    parser.add_argument("--apply", action="store_true", help="Write changes to registry")
    args = parser.parse_args()

    source_dir = Path(args.source_dir)
    registry_path = Path(args.registry)

    if not source_dir.is_dir():
        print(f"ERROR: source-dir is not a directory: {source_dir}", file=sys.stderr)
        sys.exit(1)

    sys.exit(
        run_sweep(
            source_dir,
            registry_path,
            min_score=args.min_score,
            category=args.category,
            apply=args.apply,
            tag_group=args.tag_group.strip() or None,
        )
    )


if __name__ == "__main__":
    main()
