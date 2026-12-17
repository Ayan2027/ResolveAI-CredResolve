"""FastAPI application entry point."""
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import db as dbmod
from .config import settings
from .llm.factory import provider_status
from .routers import admin, auth, prds, requests, workflow

log = logging.getLogger("resolveai")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    dbmod.init_db()
    if settings.seed_demo_data:
        from .seed import seed
        with dbmod.SessionLocal() as session:
            seed(session)
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="ResolveAI API", version="1.0.0", lifespan=lifespan,
                  description="Autonomous AI product & engineering agent – CredResolve assignment")
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"])

    @app.middleware("http")
    async def timing(request: Request, call_next):
        started = time.time()
        response = await call_next(request)
        response.headers["X-Response-Time-ms"] = str(int((time.time() - started) * 1000))
        return response

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):  # never leak a stack trace to the client
        log.exception("Unhandled error on %s", request.url.path)
        return JSONResponse(status_code=500, content={"detail": f"Internal error: {type(exc).__name__}. See server logs."})

    for r in (auth.router, requests.router, workflow.router, prds.router, admin.router):
        app.include_router(r)

    @app.get("/api/health")
    def health():
        return {"status": "ok", "llm": provider_status()}

    return app


app = create_app()
