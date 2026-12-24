"""Vercel Serverless entrypoint exporting the FastAPI application."""

from __future__ import annotations

import sys
from pathlib import Path
from urllib.parse import parse_qsl, urlencode

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from backend.app.main import app as fastapi_app  # noqa: E402


class VercelPathMiddleware:
    """Restore original request path when Vercel rewrites to /api/index."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            raw_qs = scope.get("query_string", b"").decode("latin-1")
            params = parse_qsl(raw_qs, keep_blank_values=True)
            new_params = []
            restored_path = None
            for k, v in params:
                if k == "__path" and restored_path is None:
                    restored_path = v
                else:
                    new_params.append((k, v))
            if restored_path is not None:
                scope = dict(scope)
                scope["path"] = restored_path if restored_path.startswith("/") else f"/{restored_path}"
                scope["raw_path"] = scope["path"].encode("utf-8")
                scope["query_string"] = urlencode(new_params).encode("latin-1")
        await self.app(scope, receive, send)


app = VercelPathMiddleware(fastapi_app)
