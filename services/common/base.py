"""Plumbing shared by every service: app factory, health check and SQLite access."""
import os
import secrets
import sqlite3
from contextlib import contextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class Database:
    """Each service owns one database file. No service reads another's tables."""

    def __init__(self, name: str, schema: str):
        self.path = os.getenv("DB_PATH", f"{name}.db")
        conn = sqlite3.connect(self.path)
        conn.executescript(schema)
        conn.close()

    @contextmanager
    def tx(self):
        """A write transaction. Taking the lock up front makes check-then-update safe."""
        conn = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()


def create_app(name: str) -> FastAPI:
    app = FastAPI(title=f"FactoryFlow {name} service")

    key = os.getenv("INTERNAL_KEY", "").encode()

    @app.middleware("http")
    async def gateway_only(request: Request, call_next):
        """On public hosting every service has a URL, so require the shared key (except for /health)."""
        sent = request.headers.get("x-internal-key", "").encode()
        if key and request.url.path != "/health" and not secrets.compare_digest(sent, key):
            return JSONResponse({"detail": "Use the gateway"}, status_code=403)
        return await call_next(request)

    @app.get("/health")
    def health():
        return {"service": name, "status": "ok", "version": os.getenv("APP_VERSION", "dev")}

    return app
