"""The built web UI is served from the root, without getting in the way of /api or /mcp."""
import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def dist(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><div id=root>GENIE-UI</div>", encoding="utf-8")
    (tmp_path / "assets" / "app.js").write_text("console.log('genie')", encoding="utf-8")
    return tmp_path


@pytest.fixture
def client(dist):
    with TestClient(create_app(web_dist=dist)) as c:
        yield c


def test_root_serves_the_app(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "GENIE-UI" in r.text
    assert r.headers["content-type"].startswith("text/html")


def test_client_side_routes_fall_back_to_index(client):
    r = client.get("/chat/some-conversation")
    assert r.status_code == 200
    assert "GENIE-UI" in r.text


def test_static_assets_are_served(client):
    r = client.get("/assets/app.js")
    assert r.status_code == 200
    assert "console.log" in r.text


def test_unknown_api_path_is_not_the_app(client):
    r = client.get("/api/does-not-exist")
    assert r.status_code == 404
    assert "GENIE-UI" not in r.text


def test_api_and_health_still_work(client):
    assert client.get("/healthz").json()["ok"] is True


def test_mcp_still_reached(client):
    # No token: the MCP auth layer answers, not the web UI.
    r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert r.status_code == 401
    assert "GENIE-UI" not in r.text


def test_get_mcp_is_not_the_app(client):
    assert "GENIE-UI" not in client.get("/mcp").text


def test_no_build_means_no_ui(tmp_path):
    with TestClient(create_app(web_dist=tmp_path / "missing")) as c:
        assert c.get("/").status_code == 404
