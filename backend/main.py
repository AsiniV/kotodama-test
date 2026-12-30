"""
FastAPI application factory and main entry point.
"""

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from contextlib import asynccontextmanager
import asyncio
import logging

from backend.core.config import get_settings
from backend.db.session import init_db, close_db

settings = get_settings()

# Configure logging
logging.basicConfig(
    level=getattr(logging, settings.log_level),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger("kotodama")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager for startup/shutdown events."""
    # Startup
    logger.info(f"Starting {settings.app_name} v{settings.app_version}")
    logger.info(f"Debug mode: {settings.debug}")
    
    # Initialize database
    await init_db()
    logger.info("Database initialized")
    
    from backend.api.generation import _run_and_settle
    from backend.services.generation_worker import GenerationWorker

    worker = asyncio.create_task(GenerationWorker(_run_and_settle).serve())
    try:
        yield
    finally:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
    
    # Shutdown
    logger.info("Shutting down...")
    # Phase 6: release the LangGraph Postgres checkpointer connection if the
    # orchestrator singleton ever opened one (no-op for the MemorySaver fallback).
    try:
        from backend.services import orchestration as _orchestration_module

        if _orchestration_module._orchestrator is not None:
            await _orchestration_module._orchestrator.close()
            logger.info("Checkpointer connections closed")
    except Exception as e:  # pragma: no cover - defensive shutdown path
        logger.warning("Checkpointer close failed: %s", e)
    await close_db()
    logger.info("Database connections closed")


class PrivateResponses:
    """Apply even to rejected requests, range responses and redirects without buffering ZIPs."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def private(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "private, no-store"
                headers.add_vary_header("Authorization, Cookie")
            await send(message)

        protected = ("/games/", "/api/v1/generation/", "/api/v1/admin/generations",
                     "/api/v1/export/", "/api/v1/marketplace/")
        use = scope["type"] == "http" and scope["path"].startswith(protected)
        await self.app(scope, receive, private if use else send)


def create_app() -> FastAPI:
    """Create and configure FastAPI application."""
    
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Modular Multi-Agent Game Generation Service on Godot",
        lifespan=lifespan,
    )
    
    # CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # Configure properly in production
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    
    app.add_middleware(PrivateResponses)

    # Exception handlers
    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception):
        logger.error(f"Unhandled exception: {exc}", exc_info=True)
        return JSONResponse(
            status_code=500,
            content={"success": False, "message": f"Internal server error: {str(exc)}"},
        )
    
    # Health check endpoints (Phase 7): the legacy root /health stays for the
    # nginx container probe; /api/v1/health is what docker-compose probes for
    # the backend container and reports real per-component status.
    from backend.api import health as health_api

    app.include_router(health_api.router, prefix="/api/v1", tags=["health"])

    @app.get("/health")
    async def health_check():
        return {"status": "healthy", "version": settings.app_version}
    
    # Root endpoint
    @app.get("/")
    async def root():
        return {
            "name": settings.app_name,
            "version": settings.app_version,
            "description": "Modular Multi-Agent Game Generation Service on Godot",
            "docs": "/docs",
        }
    
    # Register API routers (Phase 3 - UI/UX)
    from backend.api import admin, auth, billing, generation, lore, preview
    
    app.include_router(preview.assets, prefix="/games", tags=["preview"])
    app.include_router(admin.router, prefix="/api/v1/admin", tags=["admin"])
    app.include_router(billing.router, prefix="/api/v1/billing", tags=["billing"])
    app.include_router(auth.router, prefix="/api/v1/auth", tags=["auth"])
    app.include_router(generation.router, prefix="/api/v1/generation", tags=["generation"])
    app.include_router(lore.router, prefix="/api/v1/lore", tags=["lore"])
    
    # Register Phase 9 routers (Export + Marketplace)
    from backend.api import marketplace, export
    
    app.include_router(marketplace.router, prefix="/api/v1/marketplace", tags=["marketplace"])
    app.include_router(export.router, prefix="/api/v1/export", tags=["export"])
    
    logger.info("API routers registered (including Phase 9: Export + Marketplace)")
    
    logger.info("Application created successfully")
    return app


# Create app instance
app = create_app()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "backend.main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.debug,
    )
