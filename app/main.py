"""FastAPI application: REST API, MCP server at /mcp, Genie chat and the web UI, in one process."""
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app import db as dbmod
from app.api import auth as auth_api
from app.api import chat, commerce, eval_token, profile, tracking
from app.errors import TwiggyError
from app.mcp_server.server import build_mcp, build_mcp_app
from app.seed import seed


def create_app() -> FastAPI:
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
    app.mount("/", mcp_app)
    return app


app = create_app()
