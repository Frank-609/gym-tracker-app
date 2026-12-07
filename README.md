# Overload Coach

A progressive-overload gym tracker. You log your sets in a Google Sheet from your
phone at the gym. Overload Coach pulls that sheet on a schedule (or when you press
**Sync now**), finds personal records and stalled lifts, tracks weekly volume per
muscle group, and tells you what to lift next session, using the program's rule:
*if the last set beats the target by 2+ reps, make it harder next time*.

The website is at https://app-gym-tracker-prod-uor6.azurewebsites.net (online until
9 December 2026).

This repository holds the **application**. The Azure infrastructure (Terraform) and the
project report are in [gym-tracker-infra](https://github.com/Frank-609/gym-tracker-infra).

## How it works

```
Google Sheet (sets logged on the phone)
   │  "Publish to web" .xlsx link = SHEET_URL (secret, in Key Vault)
   ▼
Worker  ── runs on a schedule (`sync`) and when the queue has a request (`drain`)
   │  1. download the sheet        → Blob  raw-snapshots/YYYY/MM/DD/HHMMSS.xlsx
   │  2. parse + analyse
   │  3. every logged set          → Table sets (partition = week)
   │  4. analysis + weekly report  → Blob  reports/latest.json, reports/weekly/week-NN.md
   ▼
Web app (FastAPI) ── reads reports/latest.json and the sets table
   └─ POST /sync   → message on Queue sync-requests → worker
```

Both compute components come from **one Docker image**. The default command runs the
web app; the worker runs the same image with `python -m overload.worker sync` or
`python -m overload.worker drain`.

| Endpoint | Purpose |
|---|---|
| `GET /` | Dashboard: next session with targets and advice, PRs, stalled lifts, volume |
| `GET /next-session`, `/progress`, `/records` | The same data, one topic per page |
| `GET /health` | Liveness probe (App Service health check, availability alert) |
| `GET /health/data` | Time of the last successful sync; answers 503 when it is over an hour old (stale data alert) |
| `GET /api/sets?week=7` | Sets logged in one week, from Table storage |
| `POST /sync` | Queue a sync request (needs `ADMIN_TOKEN` when it is set) |

## Code layout

| File | Responsibility |
|---|---|
| `src/overload/config.py` | Settings from environment variables, resource names, logs and traces in App Insights |
| `src/overload/parsing.py` | Reads the workbook's Log, Program and Exercises tabs |
| `src/overload/analysis.py` | PRs, stalls, weekly volume, next-session advice, weekly report |
| `src/overload/storage.py` | Blob/Queue/Table access (Azure with managed identity, or local files) |
| `src/overload/worker.py` | Worker entry point: download → analyse → store |
| `src/overload/web.py` | Web app entry point: dashboard, API, Sync button |

## The workbook

`sample-data/training-log.xlsx` is the starting workbook. Import it into Google
Sheets, then log new sets there. The Log already holds a row for every planned set of
the remaining sessions, with the date and planned weight filled in. At the gym you
only type `reps` (and `rpe`), and change `weight_kg` if you used a different load.
Rows without reps are planned sets and are ignored. "Next session" is the first planned
session after the last one logged, so a skipped session is not asked for again.

Dropdowns and number checks on the Log columns catch typos while you type. Problems that
still get through, such as a row with reps but no weight, a duplicated set, an exercise that
isn't on the Exercises tab, or a week number that doesn't match the date, are **not**
silently dropped: they appear in a "Data checks" box on the dashboard, in the weekly
report, and as warnings in Application Insights.

- **Log**: one row per working set: `date, week, day, exercise, set, reps, weight_kg, rpe, setting, notes`.
  `weight_kg` is always the load **added**. `setting` holds machine or bench settings
  (for example `bench -3`). `notes` is for you; the app ignores it. Half-typed rows are skipped.
- **Program**: the 8-week × 3-day plan. It gives each session's target sets, reps and weight.
- **Dashboard Settings** (optional): edits the banner of the dashboard from the sheet. Cell `B1`
  is its colour (`blue`, `green`, `orange`, `red`, `purple`, `yellow`, `pink`, `teal`, `grey` or
  `black`) and cell `B2` its message. The banner also shows when the sync first saw the change.
  If the colour is empty or mistyped, the banner stays blue, and a typo is listed in the
  "Data checks" box. The old tab name, `Live`, still works.
- **Exercises**: muscle group and `load_type` for each exercise:
  - `external`: `weight_kg` is the whole load (bars, dumbbells, machines)
  - `bodyweight`: load = bodyweight + `weight_kg` (dips with a belt, hyperextension holding a plate)
  - `reps`: progress counted in reps (decline leg raises)

The sample is a real 8-week program from 2025, **replayed with shifted dates**
(week 1 = Tuesday 2026-10-13, sessions on Tue/Wed/Thu) so that week 8 falls in the last
week of the project. In this file weeks 1 to 7 are logged and week 8 is only planned. We
logged week 8 in the Google Sheet on 6 December 2026.

## Connecting the Google Sheet

1. In Google Drive: **New → File upload** → `training-log.xlsx`, then open it with Google Sheets
   (**File → Save as Google Sheets**).
2. **File → Share → Publish to web → Entire document → Microsoft Excel (.xlsx) → Publish.**
   The sheet itself stays private; only this export link can read it.
3. Copy the link (it looks like `https://docs.google.com/spreadsheets/d/e/2PACX-…/pub?output=xlsx`).
   It is a secret: in Azure it is the Key Vault secret `sheet-url`, never a file in the repository.
   A `…/pubhtml` link also works; the worker converts it.

Google refreshes a published copy within about 5 minutes of an edit.

Check the link locally before deploying:

```bash
SHEET_URL='<the link>' python -m overload.worker sync
```

## Configuration

Everything is read from environment variables (`.env.example` lists them). There are
no secrets in the code or the repository. Dates and times are in French time (`TIMEZONE` in
`config.py`), summer time included.

| Variable | Default | Meaning |
|---|---|---|
| `STORAGE_BACKEND` | `local` | `azure` in the cloud; `local` stores files under `LOCAL_DATA_DIR` |
| `STORAGE_ACCOUNT_NAME` | | Storage account holding the blobs, queue and table |
| `AZURE_CLIENT_ID` | | Client ID of the user-assigned managed identity to sign in with |
| `KEY_VAULT_URL` | | In Azure: the app reads the secrets `sheet-url` and `admin-token` from this vault |
| `PROGRAM_START` | `2026-10-13` | Date of week 1, day 1 |
| `BODYWEIGHT_KG` | `75` | Added to `weight_kg` for bodyweight exercises |
| `SHEET_URL` | | Local development: published `.xlsx` link of the Google Sheet (in Azure: secret `sheet-url`) |
| `ADMIN_TOKEN` | | Local development: protects the Sync button (in Azure: secret `admin-token`, always required) |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` | | Sends logs, exceptions and request traces to Application Insights |

## Run locally

```bash
python3.13 -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'
pytest
python -m overload.worker sync --file sample-data/training-log.xlsx
uvicorn overload.web:create_app --factory --reload --port 8000
```

Then open http://localhost:8000.

With Docker:

```bash
docker build -t overload-coach .
docker run --rm -p 8000:8000 overload-coach
```

## CI/CD

- **CI** (`.github/workflows/ci.yml`) runs on every pull request and every push to `main`: `ruff`, `pytest`, a Docker build, and a `/health` check on the built image. Branch protection on `main` requires it to pass before a merge.
- **CD** (`.github/workflows/cd.yml`) runs on `main`. It signs in to Azure with **OIDC** (no stored secret), builds the image in GitHub Actions (ACR Tasks is blocked on Azure for Students), pushes it to ACR as `gym-tracker:<commit SHA>`, and points the web app and the worker jobs at it. It is skipped until these repository variables are set from the infrastructure repo's `terraform output`: `ACR_NAME`, `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `RESOURCE_GROUP`, `WEBAPP_NAME`, `WORKER_JOBS`.

## Twelve-factor

| Factor | How it is applied |
|---|---|
| I Codebase | One repository, one image, deployed to the prod environment |
| II Dependencies | Pinned in `requirements.txt` (dev tools in `pyproject.toml`), installed in their own image layer |
| III Config | Environment variables only; secrets come from Key Vault |
| IV Backing services | Blob, Queue and Table are found by account name; local files replace them in development |
| V Build, release, run | CI builds the image; CD tags it with the commit SHA and releases it |
| VI Processes | Web and worker are stateless; all state lives in storage |
| VII Port binding | The web app listens on `$PORT` |
| VIII Concurrency | Web and worker scale separately |
| IX Disposability | Starts in seconds; a failed sync request stays on the queue and is retried, then moved to `sync-requests-poison` after 5 attempts |
| X Dev/prod parity | The same image runs locally and in Azure |
| XI Logs | Written to stdout and exported to Application Insights |
| XII Admin processes | `python -m overload.worker sync` runs as a one-off job |
