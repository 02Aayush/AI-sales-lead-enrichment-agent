# AGENTS.md

Instructions for AI coding assistants working in this repository. Read this first, then the docs it points to.

## What this project is
An AI agent that enriches sales leads. It takes a company, does live web research (search + website scrape), scores the company against an ICP, and writes back a sourced brief: summary, recent news, talking points and a draft email. It is built twice:
- **n8n** (`n8n/`): visual workflow, Google Sheets trigger → AI Agent → Sheets update.
- **Python + MCP** (`python/`): our own MCP server (`01_mcp_server.py`) and an agent loop (`03_lead_agent.py`) on Groq via the `openai` SDK, Google Sheets via OAuth, CSV fallback.

The goal now is to turn it into a deployed, **portfolio-grade product** for founders and solo sellers. See `docs/ROADMAP.md`.

## Read these for context
| File | What it tells you |
|---|---|
| `README.md` | Overview and quick start |
| `docs/ARCHITECTURE.md` | How the pieces fit, the agent loop, guardrails, output schema |
| `docs/SETUP.md` | Full setup and troubleshooting |
| `docs/STATUS.md` | What's done and verified, known gaps |
| `docs/LESSONS.md` | Problems already solved (check here before debugging) |
| `docs/ROADMAP.md` | Product plan and phases; **Phase 0 is next** |

## Current state
- Both builds work end to end (verified runs are in `docs/STATUS.md`).
- **Next:** Roadmap Phase 0: package restructure, golden-set evals, tests + CI, MCP server over streamable HTTP.

## How to run (Windows, PowerShell)
```powershell
# 1. Services (SearXNG, Crawl4AI, n8n). Needs docker/.env with CRAWL4AI_API_TOKEN
cd docker; docker compose up -d

# 2. Python environment (once)
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt

# 3. Test the MCP tools (no LLM)
.venv\Scripts\python python\02_test_mcp_tools.py

# 4. Run the agent on one lead (add --csv to use the CSV fallback)
.venv\Scripts\python python\03_lead_agent.py --limit 1
```
- Use `docker compose stop` to stop the services. **Don't** run `docker compose down` unless asked.
- The MCP server uses stdio: never `print()` to stdout in `01_mcp_server.py`; log to stderr.

## Working rules
1. **Open source first.** Prefer free, self-hostable, open-source tools (see the stack table in `docs/ROADMAP.md`). Don't add a paid service without asking.
2. **No AI attribution anywhere.** No `Co-Authored-By` trailers for AI tools, no "Generated with ..." lines in commits or PRs, and no AI assistant credited in code, comments or docs. Commits are authored by the repo owner only.
3. **Never commit secrets.** `.env`, `docker/.env`, `google-oauth-client.json` and `google-token.json` are git-ignored. Keep them that way. Use placeholders in examples and exports (credential names only, no IDs, no Sheet IDs).
4. **Ask before committing or pushing.** Make changes, show them, then commit when the owner agrees.
5. **Teach, don't just do.** The owner learns by doing. For setup tasks (accounts, consoles, Docker), give clear numbered steps with a short "why", then verify the result.
6. **Keep it simple.** Plain language in docs and answers. Small, readable code over clever abstractions.
7. **Prompts ask, code enforces.** Keep guardrails in code (tool-call budget, max steps, health check, retries), not only in the prompt.
8. **Free-tier limits are real.** Groq's free tier allows about 8K tokens/min. Keep scrapes trimmed (4000 chars), search results small (3), and process leads one at a time with a delay.

## Pinned versions and gotchas
- `mcp` 2.x: `from mcp.server.mcpserver import MCPServer`; types use snake_case (`input_schema`, `is_error`). Pinned `mcp>=2.3,<3`.
- Crawl4AI needs `CRAWL4AI_API_TOKEN` set, and requests need `Authorization: Bearer <token>`. Endpoint: `POST /md {"url": ..., "f": "fit"}`.
- SearXNG needs `json` in `search.formats` (`docker/searxng/settings.yml`).
- `gpt-oss` sometimes leaks `<|channel|>...` into tool names; the agent strips it and retries.
- Google auth uses OAuth (`gspread.oauth`) because service-account keys are blocked by org policy.
