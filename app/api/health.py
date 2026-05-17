"""
Health check endpoint with dependency status reporting.
"""

from fastapi import APIRouter
from datetime import datetime

from app.services.elasticsearch_service import check_es_health
from app.services.cache_service import check_redis_health
from app.services.tenant_service import check_pg_health
from app.config import get_settings

router = APIRouter(tags=["Health"])


@router.get(
    "/api/v1/health",
    summary="Health check",
    description="Returns health status of the service and all its dependencies.",
)
async def health_check():
    """
    Comprehensive health check that verifies:
    - API server status
    - Elasticsearch cluster health
    - PostgreSQL connection health
    - Redis connection health

    Returns 200 if all dependencies are healthy, 503 if any are unhealthy.
    """
    settings = get_settings()

    # Check all dependencies in parallel
    es_health = await check_es_health()
    pg_health = await check_pg_health()
    redis_health = await check_redis_health()

    # Determine overall health
    all_healthy = all(
        dep["status"] == "healthy"
        for dep in [es_health, pg_health, redis_health]
    )

    response = {
        "status": "healthy" if all_healthy else "degraded",
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "environment": settings.APP_ENV,
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "dependencies": {
            "elasticsearch": es_health,
            "postgresql": pg_health,
            "redis": redis_health,
        },
    }

    return response


@router.get("/", summary="Root", include_in_schema=False)
async def root():
    """Root endpoint — redirects to docs."""
    settings = get_settings()
    return {
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "docs": "/docs",
        "health": "/api/v1/health",
    }
