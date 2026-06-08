"""
agents/hermes_drafter.py
────────────────────────
Hermes pattern — adaptive productivity layer.
Calls Ollama (Hermes model on DGX Spark) to draft a personalised weekly nudge
for each overdue person.

The draft is returned as a string; the caller decides whether to review + send
manually or pass it to a channel sender.
"""

import json
import sys
from pathlib import Path

import httpx
import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.yaml"


def _load_config() -> dict:
    return yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))


def draft_nudge(person: dict, context: str = "") -> str:
    """
    Ask the Hermes model to draft a short, warm weekly nudge for `person`.

    Parameters
    ----------
    person  : dict  — registry entry for the person
    context : str   — optional extra context (recent thread summary, etc.)

    Returns
    -------
    str — the drafted message
    """
    cfg = _load_config()
    llm = cfg["llm"]["hermes"]
    base_url = llm["base_url"]
    model = llm["model"]
    temperature = llm.get("temperature", 0.7)
    max_tokens = llm.get("max_tokens", 512)

    name = person.get("name", "the contact")
    role = person.get("role", "collaborator")
    capabilities = ", ".join(person.get("capabilities", []))
    contribution = person.get("project_contribution", "")
    last_contact = person.get("last_contact") or "unknown date"
    preferred_channel = person.get("preferred_channel", "email")

    system_prompt = (
        "You are a warm and professional project coordinator. "
        "Your job is to write brief, genuine, non-spammy weekly check-in messages "
        "for project collaborators. Keep messages under 100 words. "
        "Do not use generic filler like 'Hope this finds you well'. "
        "Be specific to what they are doing on the project."
    )

    user_prompt = (
        f"Write a weekly check-in message for:\n"
        f"  Name: {name}\n"
        f"  Role: {role}\n"
        f"  Skills: {capabilities}\n"
        f"  Contribution: {contribution}\n"
        f"  Last contacted: {last_contact}\n"
        f"  Send via: {preferred_channel}\n"
    )
    if context:
        user_prompt += f"\nRecent context from our threads:\n{context}\n"

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "options": {
            "temperature": temperature,
            "num_predict": max_tokens,
        },
        "stream": False,
    }

    try:
        resp = httpx.post(
            f"{base_url}/api/chat",
            json=payload,
            timeout=60.0,
        )
        resp.raise_for_status()
        result = resp.json()
        return result["message"]["content"].strip()
    except httpx.ConnectError:
        print(
            f"  ERROR: Cannot reach Hermes at {base_url}. "
            "Is Ollama running on DGX Spark?",
            file=sys.stderr,
        )
        return f"[DRAFT FAILED — LLM unreachable] Hi {name}, just checking in on your {role} work this week."
    except Exception as exc:
        print(f"  ERROR calling Hermes: {exc}", file=sys.stderr)
        return f"[DRAFT FAILED] Hi {name}, checking in on progress — what's your status this week?"


if __name__ == "__main__":
    # Quick smoke test — load first person from registry and draft a nudge
    registry_path = ROOT / "data" / "people" / "registry.json"
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    people = registry.get("people", [])
    if not people:
        print("No people in registry yet.")
        sys.exit(0)
    person = people[0]
    print(f"Drafting nudge for: {person['name']}")
    print("─" * 60)
    print(draft_nudge(person))
