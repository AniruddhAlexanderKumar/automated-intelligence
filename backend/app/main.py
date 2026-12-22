from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from .api import auth, documents, exports, orgs
from .config import get_settings
from .db import new_session


class BodyLimit:
    """Counts bytes as they arrive, so chunked uploads without Content-Length are also capped."""

    def __init__(self, app, limit: int):
        self.app, self.limit = app, limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        seen = 0

        async def counted():
            nonlocal seen
            message = await receive()
            seen += len(message.get("body", b""))
            if seen > self.limit:
                raise HTTPException(413, "Upload is too large. Send fewer files per batch.")
            return message

        await self.app(scope, counted, send)


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="Automated Intelligence API", version="0.1.0", docs_url="/api/docs",
                  openapi_url="/api/openapi.json", redoc_url=None)
    if s.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins.split(","), allow_methods=["*"],
                           allow_headers=["authorization", "content-type", "x-api-key"])

    limit = (s.max_file_mb * min(s.max_batch_files, 40) + 1) * 1024 * 1024
    app.add_middleware(BodyLimit, limit=limit)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > limit:
            return JSONResponse({"detail": "Upload is too large. Send fewer files per batch."}, 413)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        if not request.url.path.startswith("/api/docs"):
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self' https://checkout.razorpay.com; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' blob: data:; frame-src https://api.razorpay.com https://checkout.razorpay.com; "
                "connect-src 'self' https://*.razorpay.com; object-src 'none'; base-uri 'self'")
        if s.environment == "production":
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response

    for router in (auth.router, orgs.router, documents.router, exports.router):
        app.include_router(router, prefix="/api")

    @app.get("/api/health")
    def health():
        with new_session() as db:
            db.execute(text("select 1"))
        return {"status": "ok"}

    dist = Path(s.frontend_dist)
    if (dist / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith("api/"):
                return JSONResponse({"detail": "Not found"}, 404)
            return FileResponse(dist / "index.html")

    return app


app = create_app()
