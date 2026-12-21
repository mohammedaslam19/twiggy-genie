"""FastAPI application: REST API, MCP server at /mcp, Genie chat and the web UI, in one process."""
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app import db as dbmod
from app.api import auth as auth_api
from app.api import commerce, eval_token, profile, tracking
from app.errors import TwiggyError
from app.seed import seed


@asynccontextmanager
async def lifespan(app: FastAPI):
    dbmod.init_db()
    with dbmod.SessionLocal() as session:
        seed(session)
    yield


def create_app() -> FastAPI:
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
        return {"ok": True}

    app.include_router(auth_api.router)
    app.include_router(profile.router)
    app.include_router(eval_token.router)
    app.include_router(commerce.router)
    app.include_router(tracking.router)
    return app


app = create_app()
