# Architecture: AI Sales & Lead Enrichment Agent

## 1. What this project is

A research agent for sales teams. When a new lead lands in a Google Sheet, the agent:

1. **Searches** the live web for the company (products, pricing, recent news).
2. **Scrapes** the company's website into clean text.
3. **Qualifies** the lead against an Ideal Customer Profile (ICP) rubric: score 1–10 and a Hot / Warm / Cold tier.
4. **Writes** a company summary, recent news (with source), 3 talking points and a short personalized email.
5. **Updates** the same sheet row and marks it `Enriched`.

An LLM alone would answer from outdated training data and guess. The agent instead **decides which tools to
call**, reads the live results, and only then answers. That's the difference between a chatbot and an agent.

## 2. The four building blocks of an agent

Both implementations are made of the same four parts:

| Block | What it is here | n8n | Python |
|---|---|---|---|
| **Model** | The "brain" that reasons and chooses tools | Groq Chat Model node | `openai` client pointed at Groq |
| **Instructions** | Role, ICP rubric, research budget, accuracy rules, output format | AI Agent system message + Structured Output Parser schema | `SYSTEM_PROMPT` in `03_lead_agent.py` |
| **Memory** | Short-term scratchpad for one lead: tool calls and their results | Handled inside the AI Agent node | The `messages` list in `enrich_lead()` |
| **Tools** | Hands that reach the outside world | SearXNG Tool node + "Call n8n Workflow" tool | MCP server (`01_mcp_server.py`) |

The Google Sheet is the **persistent record**: input queue and results in one place.

## 3. System context

```mermaid
flowchart LR
    U([Sales rep]) -- adds lead row --> GS[(Google Sheet<br/>Leads / sample-leads)]
    subgraph HOST["Local machine"]
        subgraph DOCKER["Docker network"]
            N8N[n8n<br/>:5678]
            SX[SearXNG<br/>:8080 → host 8888]
            C4[Crawl4AI<br/>:11235]
        end
        PY[Python agent<br/>03_lead_agent.py]
        MCP[MCP server<br/>01_mcp_server.py]
    end
    GQ[(Groq API<br/>gpt-oss-20b)]
    WEB((Public web))

    GS <-- OAuth2 --> N8N
    GS <-- OAuth2 / gspread --> PY
    N8N -- searxng:8080 --> SX
    N8N -- crawl4ai:11235 + Bearer --> C4
    PY -- MCP over stdio --> MCP
    MCP -- localhost:8888 --> SX
    MCP -- localhost:11235 + Bearer --> C4
    N8N --> GQ
    PY --> GQ
    SX --> WEB
    C4 --> WEB
```

Key points:
- **Inside Docker, services talk by name** (`searxng`, `crawl4ai`). Inside a container, `localhost` means the container itself.
- **The Python side runs on the host**, so it reaches the same services through their published ports (`localhost:8888`, `localhost:11235`).
- Published ports are bound to `127.0.0.1`, so SearXNG and Crawl4AI are only reachable from this machine.

## 4. Tool layer

| Tool | Backed by | Input | Output | Why |
|---|---|---|---|---|
| `web_search` | **SearXNG**, a self-hosted meta-search engine that queries Google, Bing, DuckDuckGo and others | `query` (+ `max_results`, default 3) | title, URL and snippet per result | Free, no API key, no quota. JSON output must be enabled in `settings.yml`. |
| `scrape_website` | **Crawl4AI**, a headless Chromium that renders JavaScript and converts the page to markdown | `url` | Main page content as markdown, **trimmed to 4,000 characters** | Modern sites need JS rendering. The `fit` filter strips menus and footers. The trim keeps every lead under Groq's free-tier token limit. |

Crawl4AI 0.9+ requires `CRAWL4AI_API_TOKEN`. Without it, the server only listens inside its own container.
Every request sends `Authorization: Bearer <token>`.

## 5. The agent loop

```mermaid
sequenceDiagram
    autonumber
    participant S as Google Sheet
    participant A as Agent
    participant M as Groq (gpt-oss-20b)
    participant T as Tools (SearXNG / Crawl4AI)
    S->>A: lead row (status = New)
    A->>M: system prompt + lead + tool list
    M-->>A: tool call: web_search("<company> product pricing news 2026")
    A->>T: run search
    T-->>A: 3 results (title, url, snippet)
    A->>M: conversation + search results
    M-->>A: tool call: scrape_website("https://company.com")
    A->>T: render + convert page
    T-->>A: markdown (≤ 4,000 chars)
    A->>M: conversation + page content
    M-->>A: final JSON (score, tier, summary, news, talking points, email)
    A->>S: update row, status = Enriched
```

The same loop as pseudocode (`enrich_lead()` in `python/03_lead_agent.py`):
```
messages = [system prompt, lead]                 ← memory starts here
repeat (max 6 steps):
    reply = model(messages, tools)               ← model thinks
    if reply asks for a tool:
        if tool budget used → tell model to finish   (guardrail)
        else result = call tool                  ← tool runs
        messages += [tool request, tool result]  ← memory grows
    else:
        return JSON from reply                   ← final answer
```

Each lead costs about **3 model calls and 4–6K tokens**.

## 6. Implementation A: n8n

```mermaid
flowchart LR
    T[Google Sheets Trigger<br/>row added, polls every minute] --> AG[AI Agent<br/>batch size 1, 60 s delay<br/>retry on fail ×3]
    GM[Groq Chat Model<br/>temperature 0.2] -. model .-> AG
    WS[web_search<br/>SearXNG Tool, 3 results] -. tool .-> AG
    SW[scrape_website<br/>Call n8n Workflow Tool] -. tool .-> AG
    OP[Structured Output Parser<br/>JSON schema] -. parser .-> AG
    AG --> EF[Edit Fields<br/>map JSON → sheet columns]
    EF --> UP[Update row in sheet<br/>match on company_name]

    subgraph SUB["Sub-workflow: Tool - Scrape Website (published)"]
        ST[When Executed by<br/>Another Workflow<br/>input: url] --> HR[HTTP Request<br/>POST crawl4ai:11235/md<br/>Bearer auth, on error continue]
        HR --> TR[Edit Fields<br/>markdown.slice 0..4000]
    end
    SW -. calls .-> ST
```

Design decisions:
- **Scraping is a sub-workflow, not an HTTP Request Tool.** n8n's HTTP Request Tool can't truncate a JSON response, and a full homepage blows Groq's 8K tokens-per-minute limit. The sub-workflow fetches, trims, and returns a single `content` field. The `url` input is filled by the model through `$fromAI()`.
- **The sub-workflow must be published.** Workflows called as tools only run their published version.
- **Batch size 1 + a 60 s delay** on the AI Agent: two leads processed in parallel share one per-minute token budget.
- **Structured Output Parser** with `minItems`/`maxItems: 3` on `talking_points`. Schema rules are hard constraints; a malformed answer is rejected and retried.
- **Simple snake_case tool names** (`web_search`, `scrape_website`) that match the prompt exactly. Names with spaces or hyphens made `gpt-oss` produce malformed tool calls.

## 7. Implementation B: Python + MCP

```mermaid
flowchart TB
    subgraph AGENT["03_lead_agent.py (MCP client)"]
        ST[open_storage<br/>Google Sheets → CSV fallback] --> HC[services_are_up<br/>health check SearXNG + Crawl4AI]
        HC --> CON[stdio_client → ClientSession<br/>initialize + list_tools]
        CON --> CV[mcp_tools_to_openai<br/>MCP schema → OpenAI tool format]
        CV --> LOOP[enrich_lead: agent loop<br/>per lead, 60 s apart]
        LOOP --> SAVE[storage.save<br/>row → Enriched]
    end
    subgraph SERVER["01_mcp_server.py (MCP server, MCPServer)"]
        WS["@mcp.tool() web_search"]
        SW["@mcp.tool() scrape_website"]
    end
    LOOP -- call_tool over stdio --> WS
    LOOP -- call_tool over stdio --> SW
    LOOP -- chat.completions --> GQ[(Groq)]
```

### Why MCP instead of plain function calls
| Plain function calling | MCP |
|---|---|
| Tool code **and** a hand-written JSON schema live inside the agent | Tools live in a separate server. The agent **discovers** them at startup (`list_tools`) |
| Changing a tool means editing the agent | The server can change or grow without touching the agent |
| Usable by this agent only | The same server works with any MCP client: Cursor, VS Code, n8n MCP Client Tool |

MCP builds each tool's description and input schema from the Python function's **name, type hints and docstring**,
so the docstrings are written for the model.

**Transport:** stdio. The agent starts the server as a child process and exchanges JSON-RPC messages over
stdin/stdout. That's why the server never prints to stdout; it logs to stderr.

### Storage
| Mode | When | How |
|---|---|---|
| **Google Sheets** (default) | `GOOGLE_SHEET_ID` set and `google-oauth-client.json` present | `gspread.oauth()`: a one-time browser login saves `google-token.json`, and later runs are silent. Scope is limited to **Sheets only**. |
| **CSV** (fallback) | Sheets not configured, login fails, or `--csv` | Reads `python/sample-leads.csv`, writes `python/enriched-leads.csv`. Re-runs continue from the output file. |

Both expose the same two methods (`load_new_leads()`, `save()`), so the agent doesn't care which one it uses.
Only rows with `status = New` are processed. A failed lead is **not** saved, so it stays `New` and is retried next run.

Why OAuth and not a service account: the Google Cloud organization enforces
`iam.disableServiceAccountKeyCreation`, so key files can't be created. A user OAuth login is the standard
alternative, and it's the same mechanism n8n uses.

## 8. Guardrails and reliability

| Risk | Guardrail | Where |
|---|---|---|
| Agent loops forever | `MAX_STEPS = 6` | Python |
| Agent over-uses a tool | Prompt asks for 1 call each; code **blocks** a 3rd call and tells the model to finish | Python `MAX_CALLS_PER_TOOL` |
| Token limit (Groq 8K TPM) | Scrape trimmed to 4,000 chars; 3 search results; one lead at a time with a 60 s gap | Both |
| `gpt-oss` leaks `<\|channel\|>` into tool names → Groq 400 `tool_use_failed` | Automatic retry (×3); name sanitizing; simple tool names | Python `ask_model()`; n8n retry on fail |
| Rate-limit (429) | SDK auto-retry with backoff (`max_retries=5`) | Python |
| Docker services down | Startup health check stops before any tokens are spent | Python `services_are_up()` |
| Site blocks scraping | Error returned as text so the agent still answers | n8n "on error: continue"; Python returns the tool error to the model |
| Hallucinated stats/news | "Never invent statistics…" rule + "No recent news found" allowed + low temperature (0.2) | Both prompts |
| Invalid final output | JSON schema parser (n8n); JSON extraction and an "only JSON" re-ask (Python) | Both |
| Secrets in git | `.env`, OAuth files and `docker/.env` are git-ignored; exported workflows contain credential names only | Repo |

## 9. Output schema

| Field | Type | Sheet column |
|---|---|---|
| `icp_fit_score` | integer 1–10 | `icp_fit_score` |
| `qualification_tier` | `Hot` \| `Warm` \| `Cold / Disqualify` | `qualification_tier` |
| `qualification_reason` | 1–2 sentences | (not stored) |
| `company_summary` | 2–3 sentences | `company_summary` |
| `recent_news` | text + source URL | `recent_news` |
| `talking_points` | exactly 3 strings → `- …` lines | `talking_points` |
| `outreach_subject` | under 50 chars | `outreach_subject` |
| `outreach_email` | under 120 words | `outreach_email` |

Plus `status` → `Enriched`. Sheet columns: `company_name, website, contact_name, contact_role, notes, status,`
followed by the fields above.
