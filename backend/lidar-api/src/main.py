import asyncio
import os
import uvicorn
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, FileResponse
from pydantic import ValidationError
from pathlib import Path
import logging

from src.api.archives import internal_router as archives_internal_router
from src.api.archives import public_router as archives_public_router
from src.api.routes import router as public_router
from src.api.routes import internal_router as jobs_internal_router
from src.api.rate_limit import PasswordLimitMiddleware
from src.api.scanner import router as scanner_router
from src.api.sqlite.index import public_router as sqlite_public_router
from src.api.sqlite.index import internal_router as sqlite_internal_router
from src.api.pod_logs import router as pod_logs_router
from src.config.settings import settings
from src.config.database import initialize_database
from src.services.pod_log_collector import start_pod_log_collector


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Handle application lifespan events"""
    # Startup
    try:
        initialize_database()
        logging.info("Database initialization completed successfully")
    except Exception as e:
        logging.error(f"Failed to initialize database during startup: {e}")
        raise

    # Start pod log collector to capture logs from failing jobs
    print(f"[STARTUP] Attempting to start pod log collector for namespace: {settings.NAMESPACE}")
    try:
        start_pod_log_collector(namespace=settings.NAMESPACE)
        print(f"[STARTUP] Pod log collector started successfully")
        logging.info(f"Pod log collector started for namespace {settings.NAMESPACE}")
    except Exception as e:
        print(f"[STARTUP] Failed to start pod log collector: {e}")
        import traceback

        traceback.print_exc()
        logging.warning(f"Failed to start pod log collector: {e}")
        # Don't fail startup if pod log collector fails
        logging.warning("Continuing without pod log collector")

    yield

    # Shutdown (if needed)
    logging.info("Application shutting down")


# Create public app (external access)
public_app = FastAPI(title="AddLidar API - Public", root_path=settings.PATH_PREFIX, lifespan=lifespan)

public_app.add_middleware(PasswordLimitMiddleware)

# Create internal app (cluster-only access)
internal_app = FastAPI(title="AddLidar API - Internal", root_path=settings.PATH_PREFIX, lifespan=lifespan)


# Shared exception handler
@public_app.exception_handler(ValidationError)
@internal_app.exception_handler(ValidationError)
async def validation_exception_handler(request: Request, exc: ValidationError):
    return JSONResponse(
        status_code=422,
        content={
            "detail": exc.errors(),
            "body": exc.model.model_dump() if exc.model else None,
        },
    )


# Public app routes
@public_app.get("/")
async def get_index():
    index_path = Path(__file__).parent.parent / "index.html"
    if index_path.exists():
        return FileResponse(index_path)
    return {"message": "Welcome to AddLidar API"}


# Internal app routes
@internal_app.get("/")
async def get_internal_index():
    return {"message": "AddLidar Internal API - Cluster Access Only"}


@internal_app.get("/health")
async def internal_health():
    return {"status": "healthy", "service": "internal"}


@public_app.get("/health")
async def public_health():
    return {"status": "healthy", "service": "public"}


# Register routers
public_app.include_router(public_router)
public_app.include_router(archives_public_router)
internal_app.include_router(archives_internal_router)
internal_app.include_router(jobs_internal_router)
internal_app.include_router(sqlite_internal_router, tags=["sqlite"])
public_app.include_router(sqlite_public_router, tags=["sqlite"])
internal_app.include_router(pod_logs_router, tags=["pod-logs"])  # Add pod logs to internal API
public_app.include_router(scanner_router)  # Scanner endpoints. The gateway does the login.


# Single startup function to run both servers
async def run_servers():

    public_port = int(os.getenv("PUBLIC_PORT", 8000))
    internal_port = int(os.getenv("INTERNAL_PORT", 8001))
    reload = os.getenv("UVICORN_RELOAD", "false").lower() == "true"

    config_public = uvicorn.Config(
        app=public_app,
        host="0.0.0.0",
        port=public_port,
        log_level="info",
        reload=reload,
    )
    config_internal = uvicorn.Config(
        app=internal_app,
        host="0.0.0.0",
        port=internal_port,
        log_level="info",
        reload=reload,
    )

    server_public = uvicorn.Server(config_public)
    server_internal = uvicorn.Server(config_internal)

    await asyncio.gather(server_public.serve(), server_internal.serve())


if __name__ == "__main__":
    asyncio.run(run_servers())

# For backwards compatibility when running with uvicorn directly
app = public_app
