"""
03_lead_agent.py — the Sales & Lead Enrichment AI Agent (Python + MCP)

Same 4 building blocks as the n8n workflow:
  - Model        : Groq (OpenAI-compatible API, so we use the `openai` library)
  - Instructions : SYSTEM_PROMPT below (role + ICP rubric + rules)
  - Memory       : the `messages` list that grows during one lead's research
  - Tools        : discovered at runtime from our MCP server (01_mcp_server.py)

Flow for each lead:
  read lead from Google Sheet -> agent loop (think -> call tool -> observe ...)
  -> final JSON -> write results back to the same row

Storage: Google Sheets by default. Falls back to CSV (python/sample-leads.csv ->
python/enriched-leads.csv) if Sheets isn't configured or fails, or with --csv.

Run:
  python python/03_lead_agent.py            # all leads with status "New"
  python python/03_lead_agent.py --limit 1  # just one lead (good for testing)
  python python/03_lead_agent.py --csv      # force the CSV fallback
"""

import argparse
import asyncio
import csv
import json
import os
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from openai import AuthenticationError, BadRequestError, OpenAI

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
load_dotenv(ROOT / ".env")

# ---------------------------------------------------------------------------
# 1. Configuration
# ---------------------------------------------------------------------------
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")

GOOGLE_SHEET_ID = os.getenv("GOOGLE_SHEET_ID", "")
GOOGLE_SHEET_TAB = os.getenv("GOOGLE_SHEET_TAB", "sample-leads")
# OAuth "Desktop app" client you download from Google Cloud (identifies this app)
GOOGLE_OAUTH_CLIENT_FILE = ROOT / os.getenv("GOOGLE_OAUTH_CLIENT_FILE", "google-oauth-client.json")
# Created automatically after your first browser login (your saved login, keep it secret)
GOOGLE_TOKEN_FILE = ROOT / os.getenv("GOOGLE_TOKEN_FILE", "google-token.json")
# Only ask for access to Google Sheets, nothing else in your Google account
GOOGLE_SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

CSV_INPUT = HERE / "sample-leads.csv"
CSV_OUTPUT = HERE / "enriched-leads.csv"

DELAY_BETWEEN_LEADS = int(os.getenv("DELAY_BETWEEN_LEADS", "60"))  # Groq free tier: 8K tokens/min
MAX_STEPS = 6  # safety limit so the agent can never loop forever
MAX_CALLS_PER_TOOL = 2  # guardrail: the prompt asks for 1 call each, the code allows at most 2

SEARXNG_URL = os.getenv("SEARXNG_URL", "http://localhost:8888")
CRAWL4AI_URL = os.getenv("CRAWL4AI_URL", "http://localhost:11235")

MCP_SERVER_FILE = HERE / "01_mcp_server.py"

# ---------------------------------------------------------------------------
# 2. Instructions (the agent's role, ICP rubric and output format)
# ---------------------------------------------------------------------------
SYSTEM_PROMPT = """
You are an expert B2B Sales Development Representative (SDR) and Research Analyst.
Research an incoming sales lead with your tools, qualify it against our Ideal Customer
Profile (ICP), summarize talking points, and draft a short personalized outreach email.

### Our Product
An AI-powered developer & data workflow platform that helps fast-growing SaaS and tech
teams automate manual research, data extraction, and internal operations.

### ICP Rubric
- Hot (8-10): B2B SaaS, developer tools, AI, fintech, or cloud infrastructure companies
  with active product launches, hiring momentum, or data/engineering teams.
- Warm (5-7): Mid-market tech-enabled businesses or agencies that could benefit from automation.
- Cold / Disqualify (1-4): Local brick-and-mortar small businesses, individuals, or companies
  with no clear need for software/data automation.

### Research Budget (follow exactly)
1. Call web_search EXACTLY ONCE with a query like "<company_name> product pricing news 2026".
2. Call scrape_website EXACTLY ONCE on the company's website URL from the lead.
3. Then immediately give your final answer. No extra searches or scrapes.
4. If a tool returns an error or no results, do NOT retry it. Continue with what you have.

### Accuracy Rules
- Never invent statistics, percentages, customer names, or results about our product.
- Only state facts found in your search or scrape results.
- If no recent news is found, say so clearly.

### Final Answer Format
Reply with ONLY a JSON object (no markdown, no code fences) with these keys:
{
  "icp_fit_score": integer 1-10,
  "qualification_tier": "Hot" | "Warm" | "Cold / Disqualify",
  "qualification_reason": "1-2 sentences",
  "company_summary": "2-3 sentences: what they build and who they serve",
  "recent_news": "most relevant recent news with source URL, or 'No recent news found.'",
  "talking_points": ["point 1", "point 2", "point 3"],
  "outreach_subject": "under 50 characters",
  "outreach_email": "under 120 words, human, specific, no buzzwords, no invented numbers"
}
talking_points must be exactly 3 separate strings, one sentence each, no numbering.
""".strip()

# Groq speaks the OpenAI API, so we only change base_url.
# max_retries: the library waits and retries automatically on rate limits (429).
llm = OpenAI(api_key=GROQ_API_KEY or "missing", base_url="https://api.groq.com/openai/v1", max_retries=5)


# ---------------------------------------------------------------------------
# 3. Model call (with a retry for a known gpt-oss glitch)
# ---------------------------------------------------------------------------
def ask_model(messages: list, tools: list):
    """Send the conversation + tool list to Groq and return the reply message.

    gpt-oss models sometimes leak an internal token into the tool name
    (e.g. 'web_search<|channel|>commentary'); Groq rejects that with a 400
    'tool_use_failed' error. It's random, so we simply ask again (max 3 times).
    """
    for attempt in range(1, 4):
        try:
            response = llm.chat.completions.create(
                model=GROQ_MODEL,
                messages=messages,
                tools=tools,
                tool_choice="auto",
                temperature=0.2,
            )
            return response.choices[0].message
        except BadRequestError as exc:
            if "tool_use_failed" in str(exc) and attempt < 3:
                print(f"    (model glitch: malformed tool call, retrying {attempt}/2)")
                continue
            raise


def parse_json_answer(text: str) -> dict:
    """Pull the JSON object out of the model's final reply."""
    text = (text or "").strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON object found")
    return json.loads(text[start : end + 1])


# ---------------------------------------------------------------------------
# 4. The agent loop: think -> call tool -> observe -> repeat -> final JSON
# ---------------------------------------------------------------------------
async def enrich_lead(session: ClientSession, tools: list, lead: dict) -> dict:
    # Memory for this one lead. Every tool result gets appended here.
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                "Research and enrich this lead:\n"
                f"- Company: {lead.get('company_name')}\n"
                f"- Website: {lead.get('website')}\n"
                f"- Contact: {lead.get('contact_name')} ({lead.get('contact_role')})\n"
                f"- Notes: {lead.get('notes') or 'None'}"
            ),
        },
    ]

    calls_per_tool = {}  # how often each tool was used for this lead

    for step in range(1, MAX_STEPS + 1):
        msg = ask_model(messages, tools)

        # No tool calls = the model thinks it's done -> this should be the final JSON
        if not msg.tool_calls:
            try:
                return parse_json_answer(msg.content)
            except ValueError:  # json.JSONDecodeError is a ValueError too
                print(f"  step {step}: reply wasn't valid JSON, asking again")
                messages.append({"role": "assistant", "content": msg.content or ""})
                messages.append({"role": "user", "content": "Reply with ONLY the JSON object."})
                continue

        # Save the model's tool request in memory (as a plain dict)
        messages.append(
            {
                "role": "assistant",
                "content": msg.content or "",
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                    }
                    for tc in msg.tool_calls
                ],
            }
        )

        # Run each requested tool THROUGH MCP, then put the result in memory
        for tc in msg.tool_calls:
            name = tc.function.name.split("<|")[0]  # strip leaked gpt-oss tokens, just in case
            args = json.loads(tc.function.arguments or "{}")
            calls_per_tool[name] = calls_per_tool.get(name, 0) + 1

            if calls_per_tool[name] > MAX_CALLS_PER_TOOL:
                # Guardrail: don't run the tool, tell the model to wrap up instead
                print(f"  step {step}: blocked extra {name} call (budget used)")
                output = f"Research budget for {name} is used up. Give your final JSON answer now."
            else:
                print(f"  step {step}: calling {name}({args})")
                result = await session.call_tool(name, args)
                output = "\n".join(c.text for c in result.content if hasattr(c, "text"))
                if result.is_error:
                    print(f"    tool error: {output[:150]}")
                    output = f"Tool error: {output}"

            messages.append({"role": "tool", "tool_call_id": tc.id, "content": output})

    raise RuntimeError(f"no final answer after {MAX_STEPS} steps")


# ---------------------------------------------------------------------------
# 5. Storage: Google Sheets (main) and CSV (fallback)
#    Both offer the same 2 methods: load_new_leads() and save(row_id, lead, result)
# ---------------------------------------------------------------------------
def build_row(headers: list, lead: dict, result: dict) -> list:
    """Merge the original lead + agent result into one row, in the sheet's column order."""
    data = dict(lead)
    data.update(result)
    data["status"] = "Enriched"
    tp = result.get("talking_points")
    if isinstance(tp, list):
        data["talking_points"] = "\n".join(f"- {p}" for p in tp)
    # Only columns that exist in the sheet are written (e.g. qualification_reason is skipped)
    return [data.get(h, "") for h in headers]


class GoogleSheetStorage:
    def __init__(self):
        import gspread  # imported here so CSV mode works even without gspread

        # First run: opens your browser to sign in with Google and saves the login
        # to GOOGLE_TOKEN_FILE. Later runs reuse (and auto-refresh) that saved login.
        client = gspread.oauth(
            scopes=GOOGLE_SCOPES,
            credentials_filename=str(GOOGLE_OAUTH_CLIENT_FILE),
            authorized_user_filename=str(GOOGLE_TOKEN_FILE),
        )
        self.ws = client.open_by_key(GOOGLE_SHEET_ID).worksheet(GOOGLE_SHEET_TAB)
        self.headers = self.ws.row_values(1)
        print(f"Storage: Google Sheet '{self.ws.spreadsheet.title}' / tab '{GOOGLE_SHEET_TAB}'")

    def load_new_leads(self) -> list:
        records = self.ws.get_all_records()  # list of dicts, one per row (header = keys)
        # Row 1 is the header, so records[0] is sheet row 2
        return [
            (i + 2, row)
            for i, row in enumerate(records)
            if str(row.get("status", "")).strip().lower() == "new"
        ]

    def save(self, row_id: int, lead: dict, result: dict) -> None:
        self.ws.update(range_name=f"A{row_id}", values=[build_row(self.headers, lead, result)])


class CsvStorage:
    def __init__(self):
        # Continue from the output file if it exists, so re-runs skip finished leads
        source = CSV_OUTPUT if CSV_OUTPUT.exists() else CSV_INPUT
        with open(source, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            self.headers = reader.fieldnames
            self.rows = list(reader)
        print(f"Storage: CSV  (reading {source.name}, writing {CSV_OUTPUT.name})")

    def load_new_leads(self) -> list:
        return [(i, row) for i, row in enumerate(self.rows) if row.get("status", "").strip().lower() == "new"]

    def save(self, row_id: int, lead: dict, result: dict) -> None:
        self.rows[row_id] = dict(zip(self.headers, build_row(self.headers, lead, result)))
        with open(CSV_OUTPUT, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=self.headers)
            writer.writeheader()
            writer.writerows(self.rows)


def open_storage(force_csv: bool):
    if force_csv:
        return CsvStorage()
    if not GOOGLE_SHEET_ID or not GOOGLE_OAUTH_CLIENT_FILE.exists():
        print(f"Google Sheets not configured (GOOGLE_SHEET_ID / {GOOGLE_OAUTH_CLIENT_FILE.name}) -> using CSV fallback")
        return CsvStorage()
    try:
        return GoogleSheetStorage()
    except Exception as exc:
        print(f"Google Sheets failed ({type(exc).__name__}: {exc}) -> using CSV fallback")
        return CsvStorage()


# ---------------------------------------------------------------------------
# 6. Main: connect to MCP server, discover tools, process leads one by one
# ---------------------------------------------------------------------------
def services_are_up() -> bool:
    """Check the Docker services before spending any Groq tokens."""
    checks = {
        "SearXNG": f"{SEARXNG_URL}/healthz",
        "Crawl4AI": f"{CRAWL4AI_URL}/health",
    }
    ok = True
    for name, url in checks.items():
        try:
            requests.get(url, timeout=5).raise_for_status()
        except requests.RequestException:
            print(f"{name} is not reachable at {url}")
            ok = False
    if not ok:
        print("Start Docker Desktop, then run in the repo's docker folder: docker compose up -d")
    return ok


def mcp_tools_to_openai(mcp_tools) -> list:
    """Convert MCP tool descriptions into the format the OpenAI/Groq API expects."""
    return [
        {
            "type": "function",
            "function": {"name": t.name, "description": t.description, "parameters": t.input_schema},
        }
        for t in mcp_tools
    ]


async def main() -> None:
    parser = argparse.ArgumentParser(description="Sales & Lead Enrichment Agent (Python + MCP)")
    parser.add_argument("--csv", action="store_true", help="use the CSV fallback instead of Google Sheets")
    parser.add_argument("--limit", type=int, default=0, help="process at most N leads")
    args = parser.parse_args()

    if not GROQ_API_KEY or GROQ_API_KEY.startswith("your_"):
        sys.exit("Missing GROQ_API_KEY: paste your Groq key into the .env file")
    if not services_are_up():
        sys.exit(1)

    storage = open_storage(args.csv)
    leads = storage.load_new_leads()
    if args.limit:
        leads = leads[: args.limit]
    if not leads:
        print("No leads with status 'New'. Nothing to do.")
        return
    print(f"{len(leads)} lead(s) to enrich with model {GROQ_MODEL}\n")

    # Start our MCP server as a background process and connect to it
    server = StdioServerParameters(command=sys.executable, args=[str(MCP_SERVER_FILE)])
    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            mcp_tools = (await session.list_tools()).tools
            tools = mcp_tools_to_openai(mcp_tools)
            print("Tools discovered via MCP:", ", ".join(t.name for t in mcp_tools), "\n")

            for n, (row_id, lead) in enumerate(leads, start=1):
                if n > 1:
                    print(f"Waiting {DELAY_BETWEEN_LEADS}s (Groq rate limit)...\n")
                    await asyncio.sleep(DELAY_BETWEEN_LEADS)

                print(f"[{n}/{len(leads)}] {lead.get('company_name')}")
                try:
                    result = await enrich_lead(session, tools, lead)
                    storage.save(row_id, lead, result)
                    print(f"  -> {result.get('qualification_tier')} ({result.get('icp_fit_score')}/10), saved\n")
                except AuthenticationError:
                    print("  -> Groq rejected the API key. Check GROQ_API_KEY in .env")
                    break  # no point trying the other leads
                except Exception as exc:
                    # Leave the row as "New" so the next run tries it again
                    print(f"  -> FAILED: {type(exc).__name__}: {exc}\n")

    print("Done.")


if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True)  # show progress immediately, line by line
    asyncio.run(main())
