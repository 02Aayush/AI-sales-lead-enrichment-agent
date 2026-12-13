"""
02_test_mcp_tools.py — test the MCP server WITHOUT any LLM (uses no Groq tokens)

What it does:
  1. Starts 01_mcp_server.py as a background process (stdio transport)
  2. Connects to it as an MCP client
  3. Lists the tools the server offers  (this is "tool discovery")
  4. Calls web_search and scrape_website once each and prints the results

Run:  python python/02_test_mcp_tools.py
"""

import asyncio
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER_FILE = Path(__file__).resolve().parent / "01_mcp_server.py"


async def main() -> None:
    # How to start the server: "python 01_mcp_server.py"
    server = StdioServerParameters(command=sys.executable, args=[str(SERVER_FILE)])

    # stdio_client starts the process and gives us 2 streams (read / write)
    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()  # MCP handshake

            # 1) Discover tools
            tools = (await session.list_tools()).tools
            print("Tools offered by the MCP server:")
            for t in tools:
                print(f"  - {t.name}: {t.description.strip().splitlines()[0]}")
                print(f"    input schema: {t.input_schema}")

            # 2) Call web_search
            print("\n=== web_search('Linear app news 2026') ===")
            result = await session.call_tool("web_search", {"query": "Linear app news 2026"})
            print(result.content[0].text)

            # 3) Call scrape_website
            print("\n=== scrape_website('https://linear.app') (first 800 chars) ===")
            result = await session.call_tool("scrape_website", {"url": "https://linear.app"})
            print(result.content[0].text[:800])


if __name__ == "__main__":
    asyncio.run(main())
