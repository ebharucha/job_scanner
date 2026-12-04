# Internship Matcher

A locally runnable full-stack app that discovers **live** internship postings, scores them against your uploaded CV with an LLM, and tracks them in SQLite. It has no mock data and no placeholder endpoints: searches call real job/search APIs, and results persist across restarts.

## Features

- PDF/DOCX CV upload with real text extraction (`pypdf`, `python-docx`); active filename and last-updated timestamp shown in the UI.
- Lookback window slider/number (1–30 days, default 7) and comma-separated keyword/track filters.
- Live discovery via Tavily, Serper, Brave, and direct Greenhouse/Lever public board APIs, across engineering and technical non-engineering tracks such as financial services, technology services, quant, data, product, and consulting.
- Publication dates verified from posting JSON-LD/meta tags (or the search provider) before filtering.
- Structured LLM evaluation using an OpenAI-compatible endpoint (default: OpenAI `https://api.openai.com/v1`, model `gpt-5.6-luna`).
- All 7 required fields on every role card, with clickable posting URLs opening in a new tab.
- Only roles available in the **USA** or **Singapore** are highlighted/tracked in the dashboard; other locations are skipped.
- Engineering vs. Non-Engineering tabs; rank-descending default sort.
- Append-only deduplication by posting URL; previous results are never deleted.
- Relevant / Not Relevant toggle with a "show hidden" filter, plus persistent per-role notes.

### Inclusion rules (as configured)

1. Explicit graduation-year / class-year mismatches are **always rejected**, regardless of rank. The student's graduation year is read from the CV (for example `Expected Graduation: May 2029`; completing sophomore year in 2027 implies 2029). Posting ranges such as "December 2027–June 2028" are checked deterministically after the LLM responds, so a contradictory LLM verdict cannot let the role through. Program-year titles like "2027 Summer Intern" are not treated as eligibility rules.
2. Roles with **unstated eligibility** or an **unverified posting date** are included only when the LLM ranks them **8 or higher**. Their date/reason fields say so explicitly.
3. Verified postings older than the lookback window are always excluded.

## Tech stack

- Backend: Python 3.10+, FastAPI, SQLite (stdlib `sqlite3`, WAL mode)
- CV parsing: `pypdf`, `python-docx`
- HTTP: `requests`, `beautifulsoup4`
- Frontend: plain HTML/CSS/JS served by FastAPI (no npm, no CDN, no build step)

## Setup

### 1. Create a virtual environment

Windows PowerShell:

```powershell
cd C:\Users\bharuced_ao\code\Internship
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

macOS / Linux:

```bash
cd /path/to/Internship
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

If PowerShell blocks the activation script, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` first.

### 2. Configure `.env`

```powershell
Copy-Item .env.example .env
```

Edit `.env`. Choose at least one **live** source:

| Source | What to set | Notes |
|---|---|---|
| Tavily (recommended) | `SEARCH_PROVIDER=tavily`, `TAVILY_API_KEY=...` | https://tavily.com |
| Serper | `SEARCH_PROVIDER=serper`, `SERPER_API_KEY=...` | https://serper.dev |
| Brave | `SEARCH_PROVIDER=brave`, `BRAVE_API_KEY=...` | https://brave.com/search/api/ |
| Greenhouse / Lever | `SEARCH_PROVIDER=boards`, `GREENHOUSE_COMPANIES=token1,token2`, `LEVER_COMPANIES=slug1,slug2` | Free public APIs; coverage limited to listed companies |
| All configured sources | `SEARCH_PROVIDER=auto` | Default in `.env.example` |

For a Greenhouse board, the token is the part after `boards.greenhouse.io/`; for Lever it is the slug after `jobs.lever.co/`.

LLM settings default to OpenCode's endpoint. If your provider requires a key, set `LLM_API_KEY`; leave it blank otherwise. You can point `LLM_BASE_URL` at any OpenAI-compatible `/v1` base URL and change `LLM_MODEL`. For an OpenAI API key, set `LLM_BASE_URL=https://api.openai.com/v1` — an `sk-proj-…` key authenticates against `api.openai.com`, not `opencode.ai`.

> The app will not invent results. If no source is configured, the search finishes with a clear error telling you what to add to `.env`.

### 3. Start the server

```powershell
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000>.

macOS/Linux users can use `python -m uvicorn ...` instead. `APP_HOST` / `APP_PORT` in `.env` are documentation defaults; pass the same values to uvicorn (or use `uvicorn app.main:app --host %APP_HOST% --port %APP_PORT%`).

## Usage

1. Upload your PDF or DOCX CV. The raw extracted text is stored in `data/internships.db`.
2. Set the lookback window (1–30 days) and optional tracks; settings save automatically. Leave tracks empty to search the full set, including financial services and technology services. Queries use the graduation year extracted from the CV.
3. Click **Run Internship Search**. The button shows live progress; searches run in a single background worker so the UI stays responsive.
4. Switch between **Engineering Roles** and **Non-Engineering Roles**. Toggle "Show Not Relevant" to see archived roles.
5. Use the Relevant checkbox and the notes textarea (Save note, or blur the field) to track applications. All edits persist immediately.

Running another search appends new unique URLs and refreshes metadata for known URLs; it never deletes roles you have archived or annotated.

## API reference

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/health` | Status, database path, enabled providers, LLM model |
| `GET` / `POST` | `/api/cv` | Read metadata / upload CV (`multipart/form-data`, field `file`) |
| `GET` / `PUT` | `/api/settings` | Read / update `{lookback_days, keywords}` |
| `POST` | `/api/search` | Start a search; returns `{job_id}` (`409` if busy, `400` if no CV) |
| `GET` | `/api/search/status` | Most recent run |
| `GET` | `/api/search/jobs/{job_id}` | Poll run status and counts |
| `GET` | `/api/roles` | `?category=all\|engineering\|non_engineering&show_hidden=true&sort=rank_desc\|posted_desc&target_only=true\|false` (USA/Singapore only by default) |
| `PATCH` | `/api/roles/{id}` | `{is_relevant?: bool, notes?: string}` |

Interactive OpenAPI docs are at <http://127.0.0.1:8000/docs>.

## Database

`data/internships.db` contains four tables: `cv_document`, `settings`, `search_runs`, and `roles`. Delete the `data/` folder to reset everything. `roles.url_key` is the normalised posting URL and is `UNIQUE`, which enforces deduplication.

## Verification / tests

```powershell
python -m compileall -q app
pytest -q
```

Tests cover CV parsing, URL normalisation, date parsing, and every inclusion/exclusion rule. They do not call external APIs.

## Troubleshooting

- **"No live job source is configured"** — add a key or board slug to `.env` and restart uvicorn (settings are read at startup).
- **"LLM request failed" / `401 Unauthorized`** — the key and endpoint must match. An `sk-proj-…` key is an OpenAI key: set `LLM_BASE_URL=https://api.openai.com/v1`. `gpt-5.6-luna` requires authentication on either endpoint. If using OpenCode's endpoint, supply a valid OpenCode key. `big-pickle` works without a key there but is subject to free usage limits. Increase `LLM_TIMEOUT_SECONDS` if requests time out.
- **"No selectable text found in this PDF"** — the PDF is a scan; export a text-based PDF or DOCX.
- **Search finds few roles** — widen the lookback window, clear track filters (the defaults already include financial and technology services), or add a web-search API key for broader coverage than public boards alone. Check that the CV states an expected graduation year; queries are built around that year.
- **Port in use** — run uvicorn with a different `--port`.
