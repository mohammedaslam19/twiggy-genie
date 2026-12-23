"""Review finding: the SSE URL carries ?token=; the access log must never record it."""
import logging

from app.main import RedactTokens


def test_access_log_redacts_token_query():
    rec = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                            ("1.2.3.4:5", "GET", "/api/orders/ord_1/events?token=tg_secret123&x=1", "1.1", 200), None)
    assert RedactTokens().filter(rec)
    assert "tg_secret123" not in rec.getMessage() and "token=***" in rec.getMessage() and "x=1" in rec.getMessage()
