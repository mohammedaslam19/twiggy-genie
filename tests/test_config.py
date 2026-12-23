from app.config import Settings


def test_render_external_url_used_when_public_url_unset(monkeypatch):
    monkeypatch.delenv("PUBLIC_URL", raising=False)
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://twiggy-genie.onrender.com/")
    assert Settings(_env_file=None).public_url == "https://twiggy-genie.onrender.com"


def test_public_url_wins(monkeypatch):
    monkeypatch.setenv("PUBLIC_URL", "https://example.com")
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://twiggy-genie.onrender.com")
    assert Settings(_env_file=None).public_url == "https://example.com"


def test_neon_url_gets_psycopg_driver(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@ep-x.ap-southeast-1.aws.neon.tech/db?sslmode=require")
    assert Settings(_env_file=None).database_url.startswith("postgresql+psycopg://u:p@ep-x")


def test_postgres_pool_fits_the_thread_pool():
    # FastAPI runs sync endpoints on up to 40 threads; a pool of 10 made requests queue under load.
    from app.db import _make_engine

    eng = _make_engine("postgresql+psycopg://u:p@localhost:5432/x")
    assert eng.pool.size() + eng.pool._max_overflow >= 30
