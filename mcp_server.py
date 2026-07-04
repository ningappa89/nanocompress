"""
Minimal MCP server for NanoCompress.

Exposes exactly one tool: compress_context.
No config system, no adapters, no plugin architecture — by design.
"""

import asyncio
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

from nanocompress import compress

server = Server("nanocompress")


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="compress_context",
            description=(
                "Compress verbose tool output (JSON, logs, or Python source) "
                "before it's added to LLM context. Strips comments/docstrings "
                "from Python (output verified to remain valid), truncates long "
                "JSON arrays, and filters logs down to errors/warnings/tracebacks. "
                "Best results on logs (~90-98% reduction). JSON reduction depends "
                "heavily on shape: minimal on dict-heavy API responses, large on "
                "array-heavy list responses. Python typically reduces 35-55% with "
                "code semantics fully preserved."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "text": {
                        "type": "string",
                        "description": "The raw content to compress.",
                    },
                    "kind": {
                        "type": "string",
                        "enum": ["auto", "python", "json", "logs"],
                        "default": "auto",
                        "description": "Content type. 'auto' detects from content.",
                    },
                    "profile": {
                        "type": "string",
                        "enum": ["safe", "balanced", "aggressive"],
                        "default": "balanced",
                        "description": "How aggressively to compress.",
                    },
                },
                "required": ["text"],
            },
        )
    ]


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    if name != "compress_context":
        raise ValueError(f"Unknown tool: {name}")

    text = arguments["text"]
    kind = arguments.get("kind", "auto")
    profile = arguments.get("profile", "balanced")

    result = compress(text, kind=kind, profile=profile)

    import json
    return [TextContent(type="text", text=json.dumps(result.to_dict()))]


async def main():
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())
