"""
FastAPI application entry point.
Configures middleware, routes, exception handlers, and lifecycle events.
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.api import documents, search, health
from app.middleware.tenant_auth import TenantAuthMiddleware
from app.middleware.rate_limiter import RateLimitMiddleware
from app.utils.exceptions import DocSearchException, docsearch_exception_handler
from app.services.elasticsearch_service import close_es_client
from app.services.cache_service import close_redis_client
from app.services.tenant_service import close_pg_pool, get_pg_pool

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifecycle — startup and shutdown hooks."""
    settings = get_settings()
    logger.info(f"Starting {settings.APP_NAME} v{settings.APP_VERSION}")

    # Initialize connections
    try:
        await get_pg_pool()
        logger.info("PostgreSQL connection pool initialized")
    except Exception as e:
        logger.error(f"Failed to connect to PostgreSQL: {e}")

    yield

    # Cleanup connections
    logger.info("Shutting down — closing connections...")
    await close_es_client()
    await close_redis_client()
    await close_pg_pool()
    logger.info("All connections closed. Goodbye!")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()

    app = FastAPI(
        title=settings.APP_NAME,
        description=(
            "A distributed document search service with multi-tenant support, "
            "full-text search, fuzzy matching, faceted search, and caching. "
            "Designed for enterprise-grade workloads."
        ),
        version=settings.APP_VERSION,
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    # ---- Exception Handlers ----
    app.add_exception_handler(DocSearchException, docsearch_exception_handler)

    # ---- Middleware (order matters: bottom = executed first) ----
    # CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Rate limiting (after tenant auth, so tenant_id is available)
    app.add_middleware(RateLimitMiddleware)

    # Tenant authentication (first middleware to run)
    app.add_middleware(TenantAuthMiddleware)

    # ---- Routes ----
    app.include_router(health.router)
    app.include_router(documents.router)
    app.include_router(search.router)

    return app


# Create the app instance
app = create_app()
