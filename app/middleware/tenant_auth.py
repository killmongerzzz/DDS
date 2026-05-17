"""
Tenant authentication middleware.
Extracts and validates the X-Tenant-ID header on every request.
"""

import logging
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.services.tenant_service import validate_tenant

logger = logging.getLogger(__name__)

# Paths that don't require tenant authentication
PUBLIC_PATHS = {"/api/v1/health", "/docs", "/openapi.json", "/redoc", "/"}


class TenantAuthMiddleware(BaseHTTPMiddleware):
    """
    Middleware that extracts X-Tenant-ID from request headers,
    validates the tenant, and injects tenant info into request state.
    """

    async def dispatch(self, request: Request, call_next):
        # Skip auth for public endpoints
        if request.url.path in PUBLIC_PATHS or request.url.path.startswith("/docs"):
            return await call_next(request)

        # Extract tenant ID from header
        tenant_id = request.headers.get("X-Tenant-ID")
        if not tenant_id:
            return JSONResponse(
                status_code=400,
                content={
                    "error": {
                        "type": "TenantHeaderMissingError",
                        "message": "Missing required header: X-Tenant-ID",
                    }
                },
            )

        # Validate tenant exists and is active
        tenant = await validate_tenant(tenant_id)
        if not tenant:
            return JSONResponse(
                status_code=403,
                content={
                    "error": {
                        "type": "TenantNotFoundError",
                        "message": f"Tenant not found or inactive: {tenant_id}",
                        "tenant_id": tenant_id,
                    }
                },
            )

        # Inject tenant info into request state for downstream handlers
        request.state.tenant_id = tenant_id
        request.state.tenant = tenant

        response = await call_next(request)
        return response
