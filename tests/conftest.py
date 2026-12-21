import os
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
def make_user(db):
    from app.services.auth import create_user

    def _make(diet="veg", allergens=(), city="Bengaluru", budget=500, **kw):
        return create_user(db, diet=diet, allergens=list(allergens), city=city, budget=budget, **kw)

    return _make
