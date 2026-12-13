# n8n workflows

| File | Workflow | Purpose |
|---|---|---|
| `lead-enrichment-main.json` | **AI SDR - Lead Research & Outreach (Main)** | Sheets trigger → AI Agent (Groq + tools + parser) → Edit Fields → update row |
| `tool-scrape-website.json` | **Lead Enrichment Agent - Tool - Scrape Website** | Sub-workflow used as the agent's `scrape_website` tool: Crawl4AI → trim to 4,000 chars |

Tested with n8n **3.4.4** (self-hosted, Docker). The exports contain **credential names only**, never secrets.
The Google Sheet ID is replaced with `YOUR_GOOGLE_SHEET_ID`.

## Import order
Create the credentials first ([docs/SETUP.md §4.1](../docs/SETUP.md#41-credentials-overview--credentials--create)).

1. **Sub-workflow first:** Workflows → **Import from File** → `tool-scrape-website.json`.
   - HTTP Request node → select your **Bearer Auth** (Crawl4AI token) credential.
   - **Publish** it. Tools only run published versions, and you must republish after every edit.
2. **Main workflow:** Import from File → `lead-enrichment-main.json`.
   - **Google Sheets Trigger** and **Update row in sheet** → select your credentials → pick your sheet and tab
     (this replaces `YOUR_GOOGLE_SHEET_ID`).
   - **Groq Chat Model** → Groq credential. **web_search** → SearXNG credential (`http://searxng:8080`).
   - **scrape_website** → Workflow: **From list** → pick the sub-workflow from step 1. The ID changes on import,
     so this link has to be re-selected. The `url` input already uses `$fromAI()`.
3. Add a lead row with `status = New` → **Execute workflow**.
4. When it works, **Publish** the main workflow so the trigger polls every minute.

## Key settings (already in the export)
| Node | Setting | Why |
|---|---|---|
| AI Agent | Batch size 1, 60 000 ms delay | Groq free tier: 8K tokens/min |
| AI Agent | Retry on fail ×3, 5 000 ms | `gpt-oss` tool-call glitches and 429s |
| Groq Chat Model | Temperature 0.2 | More reliable tool calls and JSON |
| web_search | 3 results | Fewer tokens |
| Structured Output Parser | `talking_points` minItems/maxItems 3 | Enforces exactly 3 separate points |
| Sub-workflow HTTP Request | Timeout 60 s, on error continue | Slow or blocking sites don't kill the run |
| Sub-workflow Edit Fields | `markdown.slice(0, 4000)` | Token budget |
