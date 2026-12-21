"""Genie talks to Twiggy through the same MCP server external assistants use, with the user's own token."""
import json
from dataclasses import dataclass, field
from typing import Any

from mcp.client import Client
from mcp.client.oauth import BearerAuth


@dataclass
class ToolOutcome:
    ok: bool
    data: dict[str, Any] = field(default_factory=dict)
    error: dict[str, Any] | None = None


def parse_error_text(text: str) -> dict[str, Any]:
    """Tool errors arrive as 'Error executing tool <name>: {json envelope}'."""
    try:
        return json.loads(text[text.index("{"):])
    except ValueError:
        return {"ok": False, "error_code": "TOOL_ERROR", "message": text, "hint": ""}


class McpToolbox:
    def __init__(self, base_url: str, token: str):
        self._client = Client(f"{base_url.rstrip('/')}/mcp", auth=BearerAuth(token), read_timeout_seconds=30)
        self.tools: list = []

    async def __aenter__(self) -> "McpToolbox":
        await self._client.__aenter__()
        self.tools = (await self._client.list_tools()).tools
        return self

    async def __aexit__(self, *exc) -> None:
        await self._client.__aexit__(*exc)

    async def call(self, name: str, args: dict[str, Any] | None = None) -> ToolOutcome:
        res = await self._client.call_tool(name, args or {})
        if res.is_error:
            text = res.content[0].text if res.content else ""
            return ToolOutcome(ok=False, error=parse_error_text(text))
        return ToolOutcome(ok=True, data=res.structured_content or {})
