# nexetra-people

Weekly nudge system for Nexetra project collaborators.
Tracks everyone you're pulling into the project, gathers context from WhatsApp/email/Zoom,
and uses the **Hermes** LLM (on DGX Spark) to draft personalised weekly check-ins
sent via email or WhatsApp. The **OpenClaw** monitor runs always-on to catch missed nudges.

---

## Infrastructure

| Role | Host | IP |
|------|------|----|
| Orchestration / cron / data | `ubuntu-1` | 10.0.0.200 |
| LLM inference (Hermes via Ollama) | `DGX Spark` | 10.0.0.7 |
| WhatsApp bridge (Baileys) | `ubuntu-1` | 10.0.0.200 |
| Mac Mini fallback | `Lab-station-04` | 10.0.0.241 |

---

## Quick start

### Standalone clone setup (portable)

After cloning on a new workstation:

```bash
python -m venv .venv
```

Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Linux/macOS:

```bash
source .venv/bin/activate
pip install -r requirements.txt
```

Set your SMTP password env var (never commit secrets):

```bash
export NEXETRA_SMTP_PASSWORD="your-app-password"
```

Windows PowerShell equivalent:

```powershell
$env:NEXETRA_SMTP_PASSWORD = "your-app-password"
```

### 1. Deploy to ubuntu-1

```bash
ssh user@10.0.0.200
git clone <your-repo> nexetra-people
cd nexetra-people
bash deploy/ubuntu1_setup.sh
```

### 2. Set up Hermes on DGX Spark

```bash
ssh gx10@10.0.0.7
bash /path/to/nexetra-people/deploy/ollama_setup.sh
```

### 3. Configure

Edit `config.yaml`:
- Set your SMTP host/user for email
- Confirm server IPs if different from defaults

Set the SMTP password as an env var (never in config):
```bash
export NEXETRA_SMTP_PASSWORD="your-app-password"
```

### 4. Add your people

Edit `data/people/registry.json`.  
Use `entry_template` in that file as the canonical shape for new entries, then append each new person under `people`.

### 5. Import existing conversation history

```bash
# WhatsApp export (.txt from WhatsApp → Export Chat)
python ingest/whatsapp_import.py --file data/threads/jane.txt --person-id person-001

# Email (Gmail Takeout .mbox)
python ingest/email_import.py --mbox data/threads/jane.mbox --person-id person-001

# Zoom transcript
python ingest/zoom_import.py --file data/threads/zoom_2026-06-01.txt --person-id person-001
```

### 5b. Import people from CSV files (nexetrapeopledata)

```bash
# Preview changes only
python ingest/contacts_csv_import.py

# Apply changes to data/people/registry.json
python ingest/contacts_csv_import.py --apply
```

### 5c. Sweep LinkedIn export for Nexetra/network collaborators

```bash
# Preview additions from LinkedIn export folder
python ingest/linkedin_sweep_import.py

# Apply additions to data/people/registry.json
python ingest/linkedin_sweep_import.py --apply
```

### 5d. Sweep LinkedIn export for generic business collaborators

```bash
# Preview additions from non-Nexetra business topics (e.g., Built Margins / Exhale)
python ingest/linkedin_sweep_import.py --category generic-business

# Apply additions/updates to data/people/registry.json
python ingest/linkedin_sweep_import.py --category generic-business --apply
```

### 5e. Second-pass warm network sweep (broader threshold)

```bash
# Preview broader warm-network cohort at lower score threshold
python ingest/linkedin_sweep_import.py --category generic-business --min-score 3.0 --tag-group generic-business-warm-network

# Apply warm-network cohort updates to data/people/registry.json
python ingest/linkedin_sweep_import.py --category generic-business --min-score 3.0 --tag-group generic-business-warm-network --apply
```

### 6. Start supporting services

```bash
# OpenClaw reliability monitor (background)
python agents/openclaw_monitor.py &

# WhatsApp Baileys bridge (background — scan QR on first run)
node deploy/baileys_bridge/index.js &
```

Both services bind to `127.0.0.1` by default. Use an SSH tunnel if you need to reach them from another machine.

### 7. Inspect status or dry-run the nudge cycle

```bash
python scheduler/run_nudge_cycle.py --status
# Read-only summary: overdue counts, registry size, and overdue people.

python scheduler/run_nudge_cycle.py
# Review drafts in the terminal output — nothing is sent yet.
```

### 8. Send nudges

```bash
python scheduler/run_nudge_cycle.py --send
```

---

## Dashboard

```bash
python dashboard/report.py          # overdue contacts only
python dashboard/report.py --all    # everyone
python dashboard/report.py --log    # nudge send history
```

---

## Cron schedule

Installed automatically by `ubuntu1_setup.sh`:
```
0 9 * * 1   /home/user/nexetra-people/scheduler/cron_weekly.sh
```
Runs every Monday at 09:00 on ubuntu-1. Logs go to `logs/cron-YYYYMMDD-HHMMSS.log`.

---

## Archon workflow (optional)

For deterministic, auditable pipeline runs via [Archon](https://github.com/coleam00/Archon):

```bash
archon run agents/archon/weekly_nudge.yaml
```

The workflow covers: preflight → ingest → nudge cycle → validate → OpenClaw status check.

---

## Directory structure

```
nexetra-people/
├── config.yaml                     # Global config (IPs, SMTP, LLM settings)
├── requirements.txt
├── data/
│   ├── people/registry.json        # People registry (edit this)
│   ├── threads/                    # Drop WhatsApp/email/Zoom exports here
│   └── nudge_log.json              # Auto-updated nudge history
├── ingest/
│   ├── whatsapp_import.py
│   ├── email_import.py
│   └── zoom_import.py
├── agents/
│   ├── hermes_drafter.py           # Hermes LLM draft agent (DGX Spark)
│   ├── openclaw_monitor.py         # Always-on reliability watchdog
│   └── archon/weekly_nudge.yaml    # Archon pipeline definition
├── channels/
│   ├── email_sender.py
│   └── whatsapp_sender.py
├── scheduler/
│   ├── run_nudge_cycle.py          # Main orchestrator
│   └── cron_weekly.sh              # Cron entry point
├── dashboard/
│   └── report.py                   # CLI status dashboard
├── deploy/
│   ├── ubuntu1_setup.sh            # ubuntu-1 one-time setup
│   ├── ollama_setup.sh             # DGX Spark Hermes setup
│   └── baileys_bridge/             # WhatsApp Node.js bridge
│       ├── package.json
│       └── index.js
└── logs/                           # Run logs (auto-created)
```

---

## Next steps

- [ ] Populate `data/people/registry.json` with your team
- [ ] Import comms history from WhatsApp/email/Zoom
- [ ] Fill in SMTP settings in `config.yaml`
- [ ] First QR scan to pair WhatsApp Baileys bridge
- [ ] Run dry-run, review Hermes drafts, then `--send`
