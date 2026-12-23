"""FastAPI application: REST API, MCP server at /mcp, Genie chat and the web UI, in one process."""
import logging
from urllib.parse import parse_qs
import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse

from app import db as dbmod
from app.api import auth as auth_api
from app.api import chat, commerce, eval_token, profile, tracking
from app.errors import TwiggyError
from app.mcp_server.server import build_mcp, build_mcp_app
from app.seed import seed


_TOKEN_QUERY = re.compile(r"(token=)[^&\s\"]+")


class RedactTokens(logging.Filter):
    """The SSE tracking URL carries ?token= (EventSource cannot send headers); keep it out of access logs."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(_TOKEN_QUERY.sub(r"\1***", a) if isinstance(a, str) else a for a in record.args)
        return True


logging.getLogger("uvicorn.access").addFilter(RedactTokens())


DEFAULT_WEB_DIST = Path(__file__).resolve().parent.parent / "web" / "dist"


def _token_from_query(scope) -> dict:
    """ChatGPT connectors support only OAuth or "No authentication". For the latter, /mcp also accepts
    ?token=<the same per-user token>, turned into the usual Authorization header. A real header always wins,
    and the access-log filter above redacts the query value."""
    if scope["type"] != "http" or any(k == b"authorization" for k, _ in scope.get("headers", [])):
        return scope
    tok = parse_qs(scope.get("query_string", b"").decode("latin-1")).get("token", [""])[0]
    if not tok:
        return scope
    return {**scope, "headers": [*scope.get("headers", []), (b"authorization", f"Bearer {tok}".encode("latin-1"))]}


def root_app(mcp_app, web_dist: Path | None):
    """What sits at "/": the built web UI for browser GETs, the MCP app for everything else.

    MCP keeps /mcp and /.well-known/*; /api/* never reaches here unless no route matched, and must 404.
    Unknown browser paths get index.html so client-side routes survive a page refresh.
    """
    dist = web_dist.resolve() if web_dist and (web_dist / "index.html").is_file() else None

    async def app(scope, receive, send):
        path = scope.get("path", "")
        to_mcp = (dist is None or scope["type"] != "http" or scope["method"] not in ("GET", "HEAD")
                  or path == "/mcp" or path.startswith(("/mcp/", "/.well-known/", "/api/")))
        if to_mcp:
            if path == "/mcp" or path.startswith("/mcp/"):
                scope = _token_from_query(scope)
            await mcp_app(scope, receive, send)
            return
        target = (dist / path.lstrip("/")).resolve()
        if path != "/" and target.is_file() and dist in target.parents:
            response = FileResponse(target)
        else:
            response = FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})
        await response(scope, receive, send)

    return app


def create_app(web_dist: Path | None = DEFAULT_WEB_DIST) -> FastAPI:
    mcp = build_mcp()
    mcp_app = build_mcp_app(mcp)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        dbmod.init_db()
        with dbmod.SessionLocal() as session:
            seed(session)
        # A mounted Starlette app's own lifespan does not run, so start the MCP session manager here.
        async with mcp.session_manager.run():
            yield

    app = FastAPI(title="Twiggy", lifespan=lifespan)

    @app.exception_handler(TwiggyError)
    async def _twiggy_error(_: Request, exc: TwiggyError):
        return JSONResponse(exc.envelope(), status_code=exc.http_status)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        field = ".".join(str(p) for p in first.get("loc", [])[1:])
        return JSONResponse({"ok": False, "error_code": "INVALID_INPUT",
                             "message": f"{field}: {first.get('msg', 'invalid input')}", "hint": ""},
                            status_code=422)

    @app.get("/healthz")
    def healthz():
        # The engine name only (sqlite/postgresql), never the URL, so a deploy can be verified from outside.
        return {"ok": True, "db": dbmod.engine.dialect.name}

    app.include_router(auth_api.router)
    app.include_router(profile.router)
    app.include_router(eval_token.router)
    app.include_router(commerce.router)
    app.include_router(tracking.router)
    app.include_router(chat.router)
    # Mounted last at the root so the MCP endpoint is exactly POST /mcp (no /mcp/ redirect).
    app.mount("/", root_app(mcp_app, web_dist))
    return app


app = create_app()
