"""
01_mcp_server.py — our own MCP server ("the agent's hands")

It exposes 2 tools over MCP (Model Context Protocol):
  - web_search(query)    -> SearXNG   (free, self-hosted search, running in Docker)
  - scrape_website(url)  -> Crawl4AI  (free, self-hosted scraper, running in Docker)

You normally don't run this file yourself: the agent (03_lead_agent.py) starts it
in the background and talks to it over stdin/stdout ("stdio" transport).
Any MCP client (Cursor, VS Code, n8n's MCP Client Tool...) could use it too.

IMPORTANT: with stdio transport, stdout is the MCP message channel.
Never print() to stdout here; log to stderr instead.
"""

import os
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer  # mcp 2.x (in 1.x this was FastMCP)

# Load settings from the project's .env file (one folder up from /python)
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

SEARXNG_URL = os.getenv("SEARXNG_URL", "http://localhost:8888")
CRAWL4AI_URL = os.getenv("CRAWL4AI_URL", "http://localhost:11235")
CRAWL4AI_TOKEN = os.getenv("CRAWL4AI_TOKEN", "")
MAX_SCRAPE_CHARS = int(os.getenv("MAX_SCRAPE_CHARS", "4000"))  # protects Groq's token limit


def log(msg: str) -> None:
    print(f"[mcp-server] {msg}", file=sys.stderr)


# Create the MCP server. The name is what MCP clients will see.
mcp = MCPServer("lead-research-tools")


# The @mcp.tool() decorator turns a normal function into an MCP tool.
# MCP reads the function name, type hints and docstring to build the tool
# description that the LLM sees, so write the docstring for the model.
@mcp.tool()
def web_search(query: str, max_results: int = 3) -> str:
    """Search the live web for company info, products, pricing or recent news.
    Returns a list of results with title, url and snippet."""
    log(f"web_search: {query!r}")
    resp = requests.get(
        f"{SEARXNG_URL}/search",
        params={"q": query, "format": "json"},
        timeout=30,
    )
    resp.raise_for_status()
    results = resp.json().get("results", [])[:max_results]

    # Keep only what the model needs (fewer tokens)
    lines = [
        f"- {r.get('title')}\n  url: {r.get('url')}\n  snippet: {r.get('content', '')}"
        for r in results
    ]
    return "\n".join(lines) or "No results found."


@mcp.tool()
def scrape_website(url: str) -> str:
    """Scrape a web page (homepage, pricing, news article) and return its main
    content as clean markdown. Input: the full URL including https://"""
    log(f"scrape_website: {url}")
    resp = requests.post(
        f"{CRAWL4AI_URL}/md",
        headers={"Authorization": f"Bearer {CRAWL4AI_TOKEN}"},
        json={"url": url, "f": "fit"},  # "fit" = main content only, no menus/footers
        timeout=60,
    )
    resp.raise_for_status()
    markdown = resp.json().get("markdown") or ""
    if not markdown:
        return f"Could not scrape {url}: no content returned."
    return markdown[:MAX_SCRAPE_CHARS]  # trim so we never blow the token budget


if __name__ == "__main__":
    log("starting (stdio transport)")
    mcp.run()  # default transport = stdio
