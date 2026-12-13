# Project status

```mermaid
flowchart LR
    subgraph T["Tool stack ✅"]
        SX[SearXNG] --- C4[Crawl4AI] --- D[Docker compose]
    end
    subgraph A["n8n agent ✅"]
        A1[Sheets trigger] --> A2[AI Agent + tools] --> A3[Parser] --> A4[Sheets update]
    end
    subgraph B["Python + MCP agent ✅"]
        B1[MCP server] --> B2[Agent loop] --> B3[Sheets OAuth / CSV]
    end
    subgraph N["Next ⏳"]
        N1[Evals] --- N2[Scheduling] --- N3[UI / API]
    end
    T --> A
    T --> B
    A --> N
    B --> N
    style T fill:#d5f5e3,stroke:#27ae60
    style A fill:#d5f5e3,stroke:#27ae60
    style B fill:#d5f5e3,stroke:#27ae60
    style N fill:#fef9e7,stroke:#f1c40f
```

## Checklist

| Area | Item | Status | Where |
|---|---|---|---|
| Tools | Self-hosted search (SearXNG, JSON API) | ✅ | `docker/` |
| Tools | Self-hosted JS-rendering scraper (Crawl4AI, token auth) | ✅ | `docker/` |
| Tools | One compose file, private network, localhost-only ports | ✅ | `docker/docker-compose.yml` |
| n8n | Google Sheets trigger (row added) | ✅ | `n8n/lead-enrichment-main.json` |
| n8n | AI Agent + Groq model + ICP system prompt | ✅ | main workflow |
| n8n | `web_search` (SearXNG Tool) | ✅ | main workflow |
| n8n | `scrape_website` (sub-workflow with truncation) | ✅ | `n8n/tool-scrape-website.json` |
| n8n | Structured Output Parser (JSON schema, exactly 3 talking points) | ✅ | main workflow |
| n8n | Map → update sheet row (`status = Enriched`) | ✅ | main workflow |
| n8n | Rate-limit handling (batch 1, 60 s delay, retry ×3) | ✅ | AI Agent settings |
| n8n | Published / running on schedule | ⚠️ manual runs so far | publish in the editor |
| Python | MCP server with 2 tools (stdio, `mcp` 2.x) | ✅ | `python/01_mcp_server.py` |
| Python | MCP tool test without an LLM | ✅ | `python/02_test_mcp_tools.py` |
| Python | Agent loop with tool discovery via MCP | ✅ | `python/03_lead_agent.py` |
| Python | Google Sheets via OAuth (Sheets-only scope) | ✅ | `GoogleSheetStorage` |
| Python | CSV fallback | ✅ | `CsvStorage` |
| Python | Guardrails: step limit, tool budget, health check, glitch retry, auth stop | ✅ | `03_lead_agent.py` |

## Verified runs

| Run | Lead | Result | Notes |
|---|---|---|---|
| n8n | Supabase | **Hot, 9/10** | Found "Launch Week" news with source; all columns written |
| n8n | Supabase + Local Bakery Co | **Hot 9** / **Cold 1** | Batch processing kept both under the token limit; bakery correctly disqualified (placeholder site) |
| Python + MCP | Linear | **Hot, 9/10** | Exactly 1 search + 1 scrape; news with source; email with no invented numbers |
| Python + MCP | PostHog | Enriched | Row updated in Google Sheet |

Typical cost: about 3 model calls and 4–6K tokens per lead. A run takes about 10 s per lead, plus the intentional 60 s gap between leads.

## Known gaps

### Output quality
- ⚠️ With small models, the "no invented statistics" rule isn't always followed. One n8n email still claimed a "30–50%" improvement. A larger model or a self-check step would help.
- ⚠️ News is limited to what one search and one homepage scrape surface; deeper pages (blog, pricing, press) aren't read.
- No grounding check: nothing verifies that each claim in the email appears in the sources.

### Reliability
- Free Groq tier: an 8K tokens-per-minute limit forces sequential processing; there's also a rolling daily cap.
- `gpt-oss-20b` occasionally emits malformed tool calls (handled by retries, but each costs a call).
- Failed leads stay `New` silently. There's no `Error` status or failure reason in the sheet.
- Sheet as a queue has no locking: two runners (n8n + Python) on the same tab would both process a row.

### Engineering
- No automated tests or evaluation set yet.
- The prompt is duplicated between n8n and Python, so changes must be made twice.
- The Python agent runs manually; there's no scheduler.
- The MCP server uses stdio only (local); it isn't exposed over HTTP for other machines or n8n's MCP Client node.
- Logs are console output only; no tracing of prompts and tool calls.

See [ROADMAP.md](ROADMAP.md) for how each gap gets closed.
