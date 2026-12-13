# Setup & run (Windows, PowerShell)

Each step says **what** to run and **why**. Commands run in PowerShell from the repo root unless noted.

## 0. Prerequisites
- **Docker Desktop**: runs n8n, SearXNG and Crawl4AI. Allow it about 3 GB of disk; most of that is Crawl4AI's browser.
- **Python 3.12**: for the Python version (`python --version`).
- **A Google account** that owns the leads sheet, and a **Google Cloud project** (free).
- **A Groq account**: free API key at <https://console.groq.com/keys>.
- RAM: about 3 GB free for the containers (Crawl4AI uses 1–2 GB while scraping).

## 1. Start the tool stack (Docker)

### 1.1 Secrets for the containers
```powershell
cd docker
```
```powershell
Copy-Item .env.example .env
```
Generate two random strings. Use one for `CRAWL4AI_API_TOKEN` in `docker/.env` and the other for `secret_key`
in `docker/searxng/settings.yml`:
```powershell
-join ((1..32) | ForEach-Object { '{0:x2}' -f (Get-Random -Maximum 256) })
```
*Why:* Crawl4AI 0.9+ refuses outside connections without a token; it only listens inside its own container.
SearXNG uses its secret key to sign sessions. `docker/.env` is git-ignored.

### 1.2 Start
```powershell
docker compose up -d
```
```powershell
docker compose ps
```
All three should show `Up`. The first run downloads about 3 GB.
*Why one compose file:* the containers share a private network, so n8n reaches the others by **service name**
(`http://searxng:8080`, `http://crawl4ai:11235`). Ports are bound to `127.0.0.1` for local testing only.

### 1.3 Test both tools
```powershell
(Invoke-RestMethod "http://localhost:8888/search?q=linear+app+news&format=json").results | Select-Object -First 5 title,url
```
```powershell
(Invoke-RestMethod -Method Post -Uri http://localhost:11235/md -ContentType "application/json" -Headers @{Authorization="Bearer YOUR_CRAWL4AI_TOKEN"} -Body '{"url":"https://linear.app","f":"fit"}').markdown.Substring(0,1500)
```
Playgrounds: <http://localhost:8888> (search page) and <http://localhost:11235/playground>.

> **Daily use:** `docker compose up -d` to start, `docker compose stop` to stop. `docker compose down` **deletes**
> the containers (your data volume survives, but you must `up -d` again before running anything).

## 2. Google Cloud (shared by both versions)
In <https://console.cloud.google.com>, select or create a project, then:

1. **Enable APIs:** APIs & Services → Library → enable **Google Sheets API** and **Google Drive API**.
2. **Consent screen** (Google Auth Platform → Branding / Audience):
   - **Internal** if you use a Google Workspace (company) account. Saved logins then don't expire weekly.
   - **External** for a personal Gmail. Add your address under **Test users**. Logins expire every 7 days while the app is in Testing.
3. **OAuth client for n8n:** Credentials → Create credentials → OAuth client ID → **Web application**.
   Authorized redirect URI: `http://localhost:5678/rest/oauth2-credential/callback`. Leave
   "Use this client for an AI-powered agent" **unchecked**, since n8n uses the standard Sheets API.
4. **OAuth client for Python:** Create credentials → OAuth client ID → **Desktop app** → Download JSON →
   save it as `google-oauth-client.json` in the repo root (git-ignored).

*Why not a service account?* It's simpler for scripts, but many organizations enforce
`iam.disableServiceAccountKeyCreation`, which blocks key files. User OAuth works everywhere.

## 3. The Google Sheet
Create a sheet (for example **Leads**) with a tab (for example **sample-leads**) and this header row:
```
company_name | website | contact_name | contact_role | notes | status | icp_fit_score | qualification_tier | company_summary | recent_news | talking_points | outreach_subject | outreach_email
```
Add leads with `status = New` (see `python/sample-leads.csv`). The **Sheet ID** is the long part of its URL:
`docs.google.com/spreadsheets/d/<SHEET_ID>/edit`.

## 4. n8n version
Open <http://localhost:5678> and create the owner account.

### 4.1 Credentials (Overview → Credentials → Create)
| Credential | Values |
|---|---|
| Google Sheets OAuth2 API | Client ID + Secret from step 2.3 → **Sign in with Google** |
| Google Sheets Trigger OAuth2 API | Same client → Sign in |
| Groq | Your Groq API key |
| SearXNG | API URL: `http://searxng:8080` |
| Bearer Auth | Your Crawl4AI token |

### 4.2 Import the workflows
Follow [n8n/README.md](../n8n/README.md). In short: import `tool-scrape-website.json` first and **publish it**,
then import `lead-enrichment-main.json`, pick your sheet in both Google nodes, and point `scrape_website` at the sub-workflow.

### 4.3 Run
Add a row with `status = New` → **Execute workflow**. Check **Executions** for `web_search` → `scrape_website` → parser → sheet update.
**Publish** the main workflow to make the trigger poll every minute on its own.

## 5. Python + MCP version

### 5.1 Virtual environment
```powershell
python -m venv .venv
```
```powershell
.venv\Scripts\python -m pip install -r requirements.txt
```
*Why:* a private set of packages for this project. Note that `mcp` is pinned to **2.x**: tutorials written for
1.x import `FastMCP`, which is called `MCPServer` in 2.x.

### 5.2 Settings
```powershell
Copy-Item .env.example .env
```
Fill in `GROQ_API_KEY`, `CRAWL4AI_TOKEN` (same as `docker/.env`), `GOOGLE_SHEET_ID` and `GOOGLE_SHEET_TAB`.
*Why:* `python-dotenv` loads it at startup, and `.env` is git-ignored.

### 5.3 Test the MCP tools (no LLM, no tokens)
```powershell
.venv\Scripts\python python\02_test_mcp_tools.py
```
You should see the two discovered tools with their schemas, 3 search results and a markdown excerpt.

### 5.4 Run the agent
```powershell
.venv\Scripts\python python\03_lead_agent.py --limit 1
```
First run: a browser opens. Sign in with the sheet's owner account and click **Allow**. If you see "Google hasn't
verified this app", click **Continue**; it's your own app. The login is saved to `google-token.json`.

| Command | What it does |
|---|---|
| `python\03_lead_agent.py` | All `New` leads, 60 s apart |
| `python\03_lead_agent.py --limit 1` | One lead (testing) |
| `python\03_lead_agent.py --csv` | CSV fallback: `python/sample-leads.csv` → `python/enriched-leads.csv` |

Expected output:
```
Storage: Google Sheet 'Leads' / tab 'sample-leads'
1 lead(s) to enrich with model openai/gpt-oss-20b
Tools discovered via MCP: web_search, scrape_website
[1/1] Linear
  step 1: calling web_search({'max_results': 3, 'query': 'Linear product pricing news 2026'})
  step 2: calling scrape_website({'url': 'https://linear.app'})
  -> Hot (9/10), saved
```

> If both the n8n workflow (published) and the Python agent watch the **same tab**, both will pick up new rows.
> Give Python its own tab via `GOOGLE_SHEET_TAB`.

## 6. Troubleshooting
| Symptom | Fix |
|---|---|
| Crawl4AI `ERR_EMPTY_RESPONSE` / "connection was closed" | `CRAWL4AI_API_TOKEN` not set, so it only listens inside the container. Set it, then `docker compose up -d` |
| Crawl4AI `401 Unauthorized` | Missing or wrong `Authorization: Bearer` token |
| SearXNG `403 Forbidden` | `json` missing under `search.formats` in `settings.yml`; then `docker compose restart searxng` |
| n8n `ECONNREFUSED localhost:...` | Inside n8n use `http://searxng:8080` / `http://crawl4ai:11235`, not `localhost` |
| n8n "Workflow is not active and cannot be executed" | Publish the scrape sub-workflow (and republish after every edit) |
| `tool_use_failed` / name contains `<\|channel\|>` | gpt-oss glitch. Use simple snake_case tool names, temperature 0.2, retry on fail |
| Groq `429` / "Rate limit reached ... TPM" | One lead at a time, a 60 s delay, smaller scrape (4,000 chars), 3 search results |
| Run looks stuck | Usually the intentional 60 s delay between leads, or silent 429 backoff |
| Python: "SearXNG is not reachable" | Docker containers not running; run `docker compose up -d` in `docker/` |
| Python: "Missing GROQ_API_KEY" / "Groq rejected the API key" | Fix `GROQ_API_KEY` in `.env` |
| Python: `Google Sheets failed (... invalid_grant ...)` | Saved login expired: delete `google-token.json` and run again |
| Python: "No leads with status 'New'" | Every row is already `Enriched`; add a row or set one back to `New` |
| Python: `Connection closed` at start | Run `.venv\Scripts\python python\01_mcp_server.py` directly to see the real error |

More background on each issue: [LESSONS.md](LESSONS.md).
