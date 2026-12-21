import httpx
import pytest

from app.agent.gemini import to_gemini_declarations
from app.agent.mcp_client import McpToolbox

pytestmark = pytest.mark.anyio


def _token(base):
    return httpx.post(f"{base}/api/eval/token",
                      json={"diet": "nonveg", "allergens": [], "city": "Bengaluru"}).json()["token"]


async def test_toolbox_lists_and_calls(live_server):
    async with McpToolbox(live_server, _token(live_server)) as box:
        assert len(box.tools) == 8
        ok = await box.call("get_menu", {"restaurant_id": "R001"})
        assert ok.ok and ok.data["restaurant"]["id"] == "R001"
        bad = await box.call("place_order", {"confirmation_id": "x"})
        assert not bad.ok and bad.error["error_code"] == "CONFIRMATION_INVALID"
        decls = to_gemini_declarations(box.tools)
    assert sorted(d.name for d in decls) == sorted(t.name for t in box.tools)
    assert all(d.parameters_json_schema for d in decls)
