"""Call the connector's MCP tools from a terminal, the same way Claude Desktop does (over stdio).

    py dev/mcp_call.py calls.json      calls.json = [["tool_name", {args}], ...]
    py dev/mcp_call.py list            list the tools

Handy for testing a change without restarting Claude Desktop.
"""
import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent.parent


async def main() -> None:
    arg = sys.argv[1] if len(sys.argv) > 1 else "list"
    calls = [["__list__", {}]] if arg == "list" else json.loads(Path(arg).read_text(encoding="utf-8-sig"))
    params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "bambu-studio" / "server.py")], env=dict(os.environ))
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            for name, args in calls:
                print(f"===== {name} {json.dumps(args)}")
                if name == "__list__":
                    for t in (await s.list_tools()).tools:
                        print(f"- {t.name}")
                    continue
                res = await s.call_tool(name, args)
                print("error:", getattr(res, "is_error", getattr(res, "isError", None)))
                for c in res.content:
                    print(getattr(c, "text", c))


asyncio.run(main())
