# Roadmap: from working agent to production-grade

Each stage builds on the previous one and teaches a distinct skill. Do one feature per branch or PR.

```mermaid
flowchart LR
    S1[Stage 1<br/>Harden &<br/>automate] --> S2[Stage 2<br/>Better research<br/>& grounding]
    S2 --> S3[Stage 3<br/>Evaluation &<br/>observability]
    S3 --> S4[Stage 4<br/>Production<br/>engineering]
    S4 --> S5[Stage 5<br/>Multi-agent &<br/>integrations]
```

## Stage 1: Harden and automate
*Skill: running an agent unattended.*
- Publish the n8n workflow; schedule the Python agent (Windows Task Scheduler or a cron container).
- Write failures back to the sheet: `status = Error` + an `error_reason` column, with retry on the next run.
- Add `qualification_reason` and `sources` columns (URLs actually used).
- One shared prompt file used by both n8n and Python (prompt as config, not code).
- Skip the outreach email for `Cold / Disqualify` leads.
- Give each runner its own tab, or add a `locked_by` column, so n8n and Python never process the same row.

## Stage 2: Better research and grounding
*Skill: retrieval quality for agents.*
- Let the agent pick 1–2 extra pages from search results (pricing, blog, press), within a token budget.
- Summarize each page before passing it to the model (map-reduce) instead of hard truncation.
- **Grounding check:** a second, cheap model call verifies that every claim in the email appears in the sources; regenerate if not.
- Company enrichment fields: industry, size, HQ, funding (structured extraction with Crawl4AI's JSON mode).
- Try larger or alternative Groq models (`gpt-oss-120b`, `llama-3.3-70b-versatile`) and compare.

## Stage 3: Evaluation and observability
*Skill: measuring an agent, which is what separates demos from products.*
- Golden set: 20–30 leads with an expected tier and known facts.
- Metrics: tier accuracy, score error, groundedness (LLM-as-judge), tool calls per lead, tokens, latency, cost.
- Tracing with Langfuse or LangSmith: every prompt, tool call and token count.
- A `python -m eval.run` command; run it on every prompt or model change.

## Stage 4: Production engineering
*Skill: software architecture and ops.*
- Serve the MCP server over **streamable HTTP**, so n8n's MCP Client Tool and remote agents can share it.
- FastAPI service: `POST /enrich` (single lead), `GET /health`; queue-based workers instead of polling a sheet.
- Postgres as the system of record; Google Sheets becomes a view or export.
- Tests (pytest) for storage, JSON parsing and the tool wrappers; ruff + type checks; GitHub Actions CI.
- Structured logging, timeouts, circuit breaker for SearXNG/Crawl4AI, response caching per domain.
- Secrets in a vault or env injection; container for the Python agent.

## Stage 5: Multi-agent and integrations
*Skill: agentic systems.*
- Split roles: **researcher** agent → **qualifier** agent → **copywriter** agent, orchestrated with LangGraph or n8n sub-agents.
- CRM integration (HubSpot / Salesforce) instead of a sheet; Slack alert for Hot leads.
- Human-in-the-loop: the rep approves or edits the email before it's sent (Gmail draft).
- Agent skills: reusable instruction files that teach any MCP client *how* to research leads with these tools.
