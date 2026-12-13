# Lessons learned: connecting the tools for real

Every item below happened while building this project. Each lists the symptom, the root cause and the fix.

## Infrastructure

### 1. Crawl4AI: healthy container, but "connection closed"
- **Symptom:** `docker compose ps` said `healthy`, but the browser showed `ERR_EMPTY_RESPONSE` and PowerShell said "The underlying connection was closed".
- **Cause:** Crawl4AI 0.9+ is secure by default. Without `CRAWL4AI_API_TOKEN` it binds to `127.0.0.1` **inside** the container. The health check runs inside, so it passes; everything outside fails.
- **Fix:** set `CRAWL4AI_API_TOKEN`. The server then listens on all interfaces and requires `Authorization: Bearer <token>` on every request.
- **Lesson:** a green health check only proves the service works from where the check runs.

### 2. SearXNG returns HTML, not JSON
- **Cause:** by default SearXNG only serves the HTML UI, and API clients get `403`.
- **Fix:** add `json` under `search.formats` in `settings.yml`, and disable the limiter for private use.

### 3. `localhost` inside a container
- **Cause:** from n8n's container, `localhost` is n8n itself.
- **Fix:** use Docker service names (`searxng:8080`, `crawl4ai:11235`). The Python agent runs on the host, so it uses the published `localhost` ports instead.

### 4. All searches failed after a restart
- **Symptom:** the Python agent called `web_search` 6 times in a row, then failed with "no final answer".
- **Cause:** the containers had been removed (`docker compose down`). Every tool call returned a connection error, and the model kept retrying.
- **Fix:** a startup **health check** that stops before spending tokens; a prompt rule "don't retry failed tools"; a code-level **tool budget** (max 2 calls per tool).
- **Lesson:** prompts *ask*, code *enforces*. Put limits where the model can't ignore them.

## Model (Groq free tier)

### 5. `<|channel|>commentary` in tool names
- **Symptom:** Groq `400 tool_use_failed`: "attempted to call tool `Scrape_Website_-_Crawl4AI<|channel|>commentary`".
- **Cause:** `gpt-oss` models use an internal message format, and its tokens sometimes leak into the tool name. Messy names (spaces, hyphens, mixed case) and higher temperature make it more frequent.
- **Fix:** rename tools to simple snake_case (`web_search`, `scrape_website`) that match the prompt exactly; temperature 0.2; retry on failure (n8n setting, plus `ask_model()` in Python).

### 6. Tokens-per-minute limit (8K)
- **Symptom:** `429 Rate limit reached ... TPM: Limit 8000`. Every failing run had **two leads in one trigger batch**.
- **Cause:** n8n processes items in parallel, so two agent conversations share one minute's budget. Full scraped homepages made it worse.
- **Fix:** trim scrapes to 4,000 chars, 3 search results, and AI Agent **batch size 1 with a 60 s delay** (the Python agent sleeps 60 s between leads). About 4–6K tokens per lead now fits.
- **Lesson:** a run that "looks stuck" is often an intentional delay or a silent SDK backoff. Check timestamps before assuming a bug.

### 7. Prompt rules vs. schema rules
- **Symptom:** `talking_points` came back as one string containing "1. … 2. … 3. …".
- **Fix:** keep the semantic description ("concrete, specific, for a discovery call") **and** add structure: "each point is a separate array item, no numbering" plus `minItems: 3, maxItems: 3` in the JSON schema.
- **Lesson:** the description guides the model, while the schema enforces the shape and triggers a retry when it's wrong.

### 8. Invented numbers in outreach emails
- **Symptom:** emails claimed "cut pipeline time by 40%" with no source.
- **Fix:** an explicit accuracy rule at the end of the system prompt (where small models pay most attention), repeated in the field description.
- **Status:** much better (the Python runs had no invented numbers), but not guaranteed with a 20B model. See the roadmap for grounding checks.

## n8n

### 9. HTTP Request Tool can't truncate JSON
- **Cause:** the HTTP Request Tool's "optimize response" only truncates text/HTML responses, and Crawl4AI returns JSON.
- **Fix:** a small **sub-workflow** (trigger → HTTP Request → Edit Fields `markdown.slice(0, 4000)`) called through the "Call n8n Workflow" tool, with `url` filled by `$fromAI()`.

### 10. "Workflow is not active and cannot be executed"
- **Cause:** n8n 2.x+ separates drafts from published versions, and a workflow used as a tool must be **published**.
- **Fix:** publish the sub-workflow, and republish after every edit, or the agent keeps using the old version.

## Google

### 11. Service-account keys blocked by organization policy
- **Symptom:** creating a JSON key failed, because the project inherits `iam.disableServiceAccountKeyCreation` (Enforced) from the organization.
- **Fix:** don't work around a security control. Switch the Python agent to **user OAuth** (`gspread.oauth()`, Desktop-app client, Sheets-only scope). A one-time browser login saves a refreshable token.
- **Lesson:** on corporate Google Workspace, an **Internal** consent screen also avoids the 7-day token expiry of External/Testing apps.

## Python / MCP

### 12. `mcp` 2.x breaking changes
- **Symptom:** `No module named 'mcp.server.fastmcp'`, then `Connection closed` from the client.
- **Cause:** `pip install mcp` pulled 2.x. `FastMCP` was renamed `MCPServer`, and the types moved to snake_case (`input_schema`, `is_error`).
- **Fix:** update the imports and field names, and pin `mcp>=2.3,<3`.
- **Debug tip:** when an MCP client reports "connection closed", run the server file directly. The real error (usually an import) appears immediately.

### 13. stdout belongs to MCP
- With the stdio transport, stdout carries JSON-RPC messages. Any `print()` in the server corrupts the protocol, so log to stderr.

### 14. Placeholders that look like values
- `GROQ_API_KEY=your_groq_api_key_here` passed a simple "is it set?" check and burned a run on 401s.
- **Fix:** reject `your_*` placeholders at startup, and stop on the first authentication error instead of trying every lead.
