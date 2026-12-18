# AI Sales & Lead Enrichment Agent

An AI agent that takes a new sales lead from a Google Sheet, **researches the company on the live web**,
qualifies it against an Ideal Customer Profile, and writes back a fit score, company summary, recent news,
talking points and a personalized outreach email. It runs end to end with no manual steps.

It's built **twice**, the same agent in two styles, on a **fully free, self-hosted tool stack**:

| | **n8n version** (visual) | **Python + MCP version** (code) |
|---|---|---|
| Agent | n8n AI Agent node | Hand-written agent loop |
| Tools | SearXNG Tool node + Crawl4AI sub-workflow | Own **MCP server** exposing `web_search` + `scrape_website` |
| Model | Groq `openai/gpt-oss-20b` | Groq `openai/gpt-oss-20b` (OpenAI-compatible API) |
| Storage | Google Sheets (trigger + update) | Google Sheets via OAuth, **CSV fallback** |

**Stack:** n8n · Python 3.12 · MCP (Model Context Protocol) · Groq · SearXNG · Crawl4AI · Google Sheets API · Docker

```mermaid
flowchart LR
    GS[(Google Sheet<br/>new lead, status=New)] --> AG{{AI Agent<br/>Groq gpt-oss-20b}}
    AG -- "1 · web_search" --> SX[SearXNG<br/>self-hosted search]
    AG -- "2 · scrape_website" --> C4[Crawl4AI<br/>headless browser → markdown]
    SX --> AG
    C4 --> AG
    AG -- "structured JSON<br/>score · tier · news · email" --> OUT[(Same row updated<br/>status=Enriched)]
```

## Why this project is more than a tutorial
- **No paid APIs.** Search and scraping run on open-source tools in Docker (SearXNG, Crawl4AI) instead of a commercial web-data API.
- **Two implementations of one design.** The same agent is built visually (n8n) and in code (Python), so both sides of agent building are covered.
- **MCP in practice.** The Python tools live in a standalone MCP server that the agent *discovers* at runtime. The same server also plugs into Cursor, VS Code or n8n's MCP Client.
- **Built for real constraints.** Groq free-tier rate limits, a known `gpt-oss` tool-calling glitch, a company policy that blocks service-account keys, and breaking changes in `mcp` 2.x were all solved. See [docs/LESSONS.md](docs/LESSONS.md).
- **Guardrails in code.** The tool-call budget, scrape truncation, startup health checks and retry logic are enforced in code, not just requested in the prompt.

## Quick start (Python version)
Start the tools (Docker Desktop must be running):
```powershell
cd docker
```
```powershell
Copy-Item .env.example .env
```
```powershell
docker compose up -d
```
Set up Python (from the repo root):
```powershell
python -m venv .venv
```
```powershell
.venv\Scripts\python -m pip install -r requirements.txt
```
```powershell
Copy-Item .env.example .env
```
Fill in `.env` (Groq key, Crawl4AI token, Sheet ID), add `google-oauth-client.json`, then:
```powershell
.venv\Scripts\python python\02_test_mcp_tools.py
```
```powershell
.venv\Scripts\python python\03_lead_agent.py --limit 1
```
Full walkthrough, including the n8n import: [docs/SETUP.md](docs/SETUP.md).

## Files
| Path | Purpose |
|---|---|
| `python/01_mcp_server.py` | MCP server with the `web_search` (SearXNG) and `scrape_website` (Crawl4AI) tools |
| `python/02_test_mcp_tools.py` | MCP client test: discovers and calls the tools, with no LLM and no tokens used |
| `python/03_lead_agent.py` | The agent: Groq + MCP tools + agent loop + Google Sheets / CSV storage |
| `python/sample-leads.csv` | Sample leads (also the CSV-fallback input) |
| `n8n/lead-enrichment-main.json` | n8n main workflow: Sheets trigger → AI Agent → parser → Sheets update |
| `n8n/tool-scrape-website.json` | n8n sub-workflow used as the agent's scrape tool (Crawl4AI + truncation) |
| `docker/docker-compose.yml` | n8n + SearXNG + Crawl4AI on one private Docker network |
| `docker/searxng/settings.yml` | SearXNG config (JSON output enabled) |
| `.env.example` | All settings the Python version needs |

## Docs
- [Architecture](docs/ARCHITECTURE.md): components, agent loop, MCP design, both implementations, with diagrams
- [Setup](docs/SETUP.md): step-by-step, with the reason for each step
- [Status](docs/STATUS.md): what works, verified runs and known gaps
- [Lessons learned](docs/LESSONS.md): real problems hit while connecting the tools, and how they were fixed
- [Roadmap](docs/ROADMAP.md): plan to turn the agent into a deployed product (API, web app, Chrome extension, Sheets add-on)
- [n8n workflows](n8n/README.md): how to import and wire the workflows

> Learning project with a real, working implementation. The ICP, product description and sample leads are illustrative.
