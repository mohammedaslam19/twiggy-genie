import os
import shutil
import tempfile

# Tests always run on a throwaway SQLite file, never on a real DATABASE_URL.
_TMP_DIR = tempfile.mkdtemp(prefix="twiggy-test-")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DIR}/test.db"
os.environ.setdefault("GEMINI_API_KEY", "test-key")

import pytest  # noqa: E402

from app import db as dbmod  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _schema():
    from app.seed import seed

    dbmod.init_db()
    with dbmod.SessionLocal() as session:
        seed(session)
    yield
    dbmod.engine.dispose()
    shutil.rmtree(_TMP_DIR, ignore_errors=True)  # don't leave a temp DB behind on every run


@pytest.fixture
def db():
    """A session whose changes are rolled back after each test."""
    connection = dbmod.engine.connect()
    transaction = connection.begin()
    session = dbmod.SessionLocal(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(scope="session")
def live_server():
    """A real uvicorn server on a free port (MCP needs real HTTP + the app lifespan).
    Set BASE_URL=https://... to run the same tests against a deployed server instead."""
    if os.environ.get("BASE_URL"):
        yield os.environ["BASE_URL"].rstrip("/")
        return
    import socket
    import threading
    import time

    import uvicorn

    from app.main import create_app

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    server = uvicorn.Server(uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture
def make_user(db):
    from app.services.auth import create_user

    def _make(diet="veg", allergens=(), city="Bengaluru", budget=500, **kw):
        return create_user(db, diet=diet, allergens=list(allergens), city=city, budget=budget, **kw)

    return _make
