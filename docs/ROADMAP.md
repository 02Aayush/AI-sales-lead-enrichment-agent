# Roadmap: from working agent to product

The agent works today. It reads a lead from a sheet, does live web research and writes back a scored, sourced brief. This roadmap turns that engine into a **deployed product** that real people can use, built to production standards.

## Product vision

> **Lead research copilot for founders and solo sellers.** Paste a company (or open its website), and in about 30 seconds you get a brief you can trust: ICP fit score, what the company does, recent news, talking points and a draft email. **Every claim links to its source.**

**Who it's for:** founders and small teams who do outbound themselves. Today they spend 10–15 minutes researching each lead by hand, or pay for expensive tools that act as black boxes.

**What makes it different:**
| Principle | What it means in the product |
|---|---|
| **Sourced, not guessed** | Every fact in the brief and email links to the page it came from. A grounding check blocks claims without a source. |
| **Human approves** | The product drafts emails, never sends them. The user edits and approves. |
| **Your ICP, not ours** | Each user defines their own ideal customer profile; the scoring follows it. |
| **Cheap and transparent** | Self-hosted search and scraping and an open model. Cost and tokens per lead are tracked and shown. |
| **One engine, many surfaces** | The web app, Chrome extension and Sheets add-on all call the same API. |
| **Open source first, near-zero cost** | Every component is open source and self-hostable. Paid services are used only when nothing free exists, and always behind a switch. |

## Open-source stack

| Layer | Tool | License | Notes |
|---|---|---|---|
| Search | SearXNG | AGPL-3.0 | Already in use |
| Scraping | Crawl4AI | Apache-2.0 | Already in use |
| LLM (model) | gpt-oss-20b / 120b, Llama 3.x, Qwen | Open weights | Same model everywhere |
| LLM (runtime) | **Ollama** (self-hosted) or Groq free tier | MIT / free API | A config switch picks one; Ollama for local dev and evals, Groq when there isn't enough RAM or GPU |
| Tool protocol | MCP Python SDK | MIT | Already in use |
| API | FastAPI | MIT | |
| Queue | arq + **Valkey** (Redis fork) | MIT / BSD | |
| Database | PostgreSQL | PostgreSQL License | |
| Auth | FastAPI-Users (magic link + Google OAuth) | MIT | No paid auth provider |
| Frontend | React + Vite, shadcn/ui | MIT | |
| Tracing | **Langfuse** (self-hosted) | MIT | |
| Monitoring | Uptime Kuma | MIT | |
| CRM integration | **Twenty** (open-source CRM) | AGPL-3.0 | HubSpot's free tier as an optional connector |
| Automation | n8n (self-hosted) | Sustainable Use License | Free to self-host; source-available, not OSI open source |
| Tests / CI | pytest, ruff, mypy, GitHub Actions | MIT | Actions is free for public repos |

**The only things that may cost money:**
- **A server.** Options: run locally and share with a free Cloudflare Tunnel, or use a free cloud tier (e.g. Oracle Cloud's always-free ARM VM, which has enough RAM for Crawl4AI). A small VPS is about $5/month if needed.
- **A domain.** Optional; a free subdomain (Cloudflare Tunnel, DuckDNS) works for a demo.

## Target architecture

```mermaid
flowchart LR
    subgraph Surfaces
        W[Web app]
        X[Chrome extension]
        G[Google Sheets add-on]
        N[n8n / Cursor<br/>via MCP]
    end
    W & X & G --> API[FastAPI<br/>/enrich, /leads, /icp]
    API --> Q[(Job queue)]
    Q --> WK[Enrichment worker<br/>agent loop]
    WK --> MCP[MCP server<br/>streamable HTTP]
    N --> MCP
    MCP --> S[SearXNG]
    MCP --> C[Crawl4AI]
    WK --> LLM[Open-weight LLM<br/>Ollama or Groq]
    API & WK --> DB[(Postgres<br/>users, ICPs, leads,<br/>briefs, sources)]
    WK --> T[Tracing<br/>Langfuse]
```

What changes from today:
- **Postgres becomes the system of record.** Google Sheets becomes one of several surfaces.
- **The agent loop runs in a background worker.** The API returns a job ID right away, and the client checks back for the result.
- **The MCP server runs over HTTP.** The worker, n8n and Cursor all share the same tools.

## Plan (about 10+ hours/week, ~10 weeks)

```mermaid
flowchart LR
    P0[Phase 0<br/>Foundations] --> P1[Phase 1<br/>Engine as API]
    P1 --> P2[Phase 2<br/>Web app v1]
    P2 --> P3[Phase 3<br/>Deploy & launch]
    P3 --> P4[Phase 4<br/>Chrome extension]
    P4 --> P5[Phase 5<br/>Sheets add-on]
    P5 --> P6[Phase 6<br/>Quality & growth]
```

### Phase 0: Foundations (week 1)
*Measure first, so every later change can be compared against a baseline.*
- Restructure into a package (`app/agent`, `app/tools`, `app/api`, `app/storage`), with the prompt and ICP rubric moved into config files.
- **Golden set:** 20–30 leads with the expected tier and known facts. A `python -m eval.run` command reports tier accuracy, groundedness, tool calls, tokens, latency and cost per lead.
- pytest for parsing, storage and tool wrappers; ruff + type checks; GitHub Actions CI.
- Serve the MCP server over streamable HTTP (keep stdio as an option).

### Phase 1: Engine as an API (weeks 2–3)
*Make the agent a reliable service.*
- FastAPI: `POST /enrich` (company name + website) returns a job ID; `GET /jobs/{id}`; `GET /health`.
- Postgres tables: users, icp_profiles, leads, briefs, sources, runs (tokens, cost, latency, error).
- Background worker with a queue (arq + Valkey), retries, timeouts and an `error` status with a reason.
- Output includes a **`sources` list**; each talking point and news item references a source.
- **Grounding check:** a second, cheap model call verifies that the email's claims appear in the sources; regenerate or drop the claim if not.
- Cache scrapes per domain (e.g. 7 days) to save time and tokens.
- Skip the email for Cold/Disqualified leads.

### Phase 2: Web app v1 (weeks 4–5)
*The first surface a non-technical person can use.*
- Sign-in with FastAPI-Users (magic link or Google), one workspace per user.
- **ICP setup:** a short form (target industries, company size, signals, disqualifiers) that replaces the hard-coded rubric.
- Add leads one at a time or by CSV upload; the results table shows tier, score and status.
- Lead detail page: the brief with **clickable citations**, and an email editor with Approve / Copy / Regenerate.
- Export to CSV.
- Per-user daily quota, to stay within model rate limits.
- Stack: React + Vite with shadcn/ui (frontend), FastAPI (backend).

### Phase 3: Deploy and launch v1 (week 6)
*A live URL is worth more than any README.*
- Docker Compose on one free or low-cost server (API, worker, Postgres, Valkey, SearXNG, Crawl4AI, Langfuse). Crawl4AI needs about 2 GB of RAM.
- HTTPS through a free Cloudflare Tunnel (or Caddy with a custom domain), secrets through environment variables, daily database backups (pg_dump).
- Self-hosted Langfuse tracing, Uptime Kuma for uptime checks and alerts.
- A 2-minute demo video, and a write-up of the eval results (accuracy, groundedness, cost per lead).
- 5–10 real founders as beta users; collect feedback.

### Phase 4: Chrome extension (weeks 7–8)
*Meet users where they research.*
- On a company website, a **Research this company** button opens a side panel with the brief.
- Uses only the page the user has open plus the API's own research. **No server-side LinkedIn scraping** (it breaks LinkedIn's terms).
- Save to a lead list in the web app; copy the email.
- Manifest V3, signs in with the same account.

### Phase 5: Google Sheets add-on (weeks 9–10)
*Keep the workflow the project started with, but make it one click.*
- Apps Script sidebar: select rows, click **Enrich**, and results fill in the row's columns.
- Calls the same API with the user's API key; no Docker or OAuth setup for the user.
- Start as a private or unlisted add-on; Marketplace publishing needs a Google review.

### Phase 6: Quality and growth (ongoing)
- **Quality from real use:** track how often an email is approved without edits, and how much is edited. Use that as the main quality metric next to the golden set.
- Compare open-weight models (`gpt-oss-120b`, Llama 3.x, Qwen) on Ollama and Groq, and route by task (a small model for extraction, a larger one for writing).
- Read 1–2 extra pages (pricing, blog, press) within a token budget; summarize each page instead of truncating.
- Structured company fields: industry, size, HQ, funding.
- Split the agent into **researcher → qualifier → copywriter** roles if the evals show it helps.
- Integrations: Gmail draft (never auto-send), Twenty CRM sync (HubSpot free tier optional), alerts for Hot leads through an n8n webhook (Slack, Telegram or email).
- Optional: bring-your-own API key (Groq, or any OpenAI-compatible endpoint).

## Where the existing builds fit
- **Python agent** → becomes the worker in Phase 1.
- **MCP server** → becomes the shared tool layer, served over HTTP.
- **n8n workflow** → stays as the no-code prototype; it can call the API or the MCP server for automations.

## Risks and how to handle them
| Risk | Mitigation |
|---|---|
| Free-tier model limits with several users | Per-user quotas, scrape caching, queue throttling, self-hosted Ollama fallback, optional bring-your-own key |
| Invented facts in emails | Sources required, grounding check, human approval before anything is sent |
| Sites that block scraping | Fall back to search snippets; mark the brief as low confidence |
| LinkedIn terms of service | No server-side LinkedIn scraping; the extension reads only the page the user has open |
| Hosting cost (Crawl4AI memory) | Free cloud tier or a home server via Cloudflare Tunnel, browser pool limits, scrape cache |

## What "done" looks like for the portfolio
- A live URL, a demo video and a public repo with CI.
- Eval numbers on the golden set: tier accuracy, groundedness %, p50 latency, cost per lead.
- Real beta users and the approve-without-edit rate.
- A write-up of the architecture and the trade-offs behind it.
