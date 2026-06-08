"""
dashboard/report.py
────────────────────
CLI dashboard — shows who is overdue, who was recently nudged, and full log.

USAGE:
  python dashboard/report.py              # show overdue
  python dashboard/report.py --all        # show everyone
  python dashboard/report.py --log        # show nudge history
"""

import argparse
import json
import sys
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.yaml"
REGISTRY_PATH = ROOT / "data" / "people" / "registry.json"
NUDGE_LOG_PATH = ROOT / "data" / "nudge_log.json"

RESET = "\033[0m"
RED = "\033[91m"
YELLOW = "\033[93m"
GREEN = "\033[92m"
BOLD = "\033[1m"
DIM = "\033[2m"


def _color(text: str, color: str) -> str:
    return f"{color}{text}{RESET}"


def _days_since(iso_date: str | None) -> int | None:
    if iso_date is None:
        return None
    return (date.today() - date.fromisoformat(iso_date)).days


def show_status(show_all: bool = False) -> None:
    cfg = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    default_freq = cfg["project"]["nudge_frequency_days"]
    registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    people = registry.get("people", [])

    print(f"\n{BOLD}Nexetra People — Nudge Dashboard{RESET}  ({date.today()})\n")
    print(f"  {'Name':<22} {'Role':<20} {'Last Contact':<14} {'Days Ago':>8}  {'Status'}")
    print("  " + "─" * 76)

    overdue_count = 0
    for p in people:
        freq = p.get("nudge_frequency_days", default_freq)
        last = p.get("last_contact")
        days = _days_since(last)

        if days is None:
            status = _color("● NEVER CONTACTED", RED)
            overdue_count += 1
        elif days >= 2 * freq:
            status = _color(f"● CRITICAL ({days}d > 2× threshold)", RED)
            overdue_count += 1
        elif days >= freq:
            status = _color(f"▲ OVERDUE ({days}d ≥ {freq}d)", YELLOW)
            overdue_count += 1
        else:
            status = _color(f"✓ OK ({days}d / {freq}d)", GREEN)
            if not show_all:
                continue   # hide up-to-date contacts unless --all

        name = p.get("name", p["id"])[:21]
        role = p.get("role", "")[:19]
        last_str = last or "—"
        days_str = str(days) if days is not None else "—"
        print(f"  {name:<22} {role:<20} {last_str:<14} {days_str:>8}  {status}")

    print()
    if overdue_count == 0:
        print(_color("  All contacts are up to date.", GREEN))
    else:
        print(_color(f"  {overdue_count} contact(s) need a nudge.", YELLOW))
    print()


def show_log(last_n: int = 20) -> None:
    nudge_log = json.loads(NUDGE_LOG_PATH.read_text(encoding="utf-8"))
    registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    id_to_name = {p["id"]: p["name"] for p in registry.get("people", [])}

    if not nudge_log:
        print("No nudges sent yet.")
        return

    recent = nudge_log[-last_n:]
    print(f"\n{BOLD}Nudge Log (last {len(recent)} entries){RESET}\n")
    print(f"  {'Date':<12} {'Name':<22} {'Channel':<12} {'Dry Run':<8}  Preview")
    print("  " + "─" * 80)
    for entry in reversed(recent):
        pid = entry.get("person_id", "?")
        name = id_to_name.get(pid, pid)[:21]
        channel = entry.get("channel", "?")[:11]
        dry = "YES" if entry.get("dry_run") else "no"
        dt = entry.get("date", "")[:10]
        preview = entry.get("draft_preview", "")[:40].replace("\n", " ")
        print(f"  {dt:<12} {name:<22} {channel:<12} {dry:<8}  {DIM}{preview}…{RESET}")
    print()


def main() -> None:
    parser = argparse.ArgumentParser(description="Nexetra nudge dashboard")
    parser.add_argument("--all", action="store_true", help="Show all contacts, not just overdue")
    parser.add_argument("--log", action="store_true", help="Show nudge send history")
    args = parser.parse_args()

    if args.log:
        show_log()
    else:
        show_status(show_all=args.all)


if __name__ == "__main__":
    main()
