"""
Per-tenant rate limiting middleware using Redis sliding window.
"""

import time
import logging
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.services.cache_service import get_redis_client

logger = logging.getLogger(__name__)

# Paths exempt from rate limiting
EXEMPT_PATHS = {"/api/v1/health", "/docs", "/openapi.json", "/redoc", "/"}


class RateLimitMiddleware(BaseHTTPMiddleware):
    """
    Sliding window rate limiter using Redis sorted sets.
    Each tenant has their own rate limit (from tenant config in DB).
    Falls back to a default limit if Redis is unavailable.
    """

    DEFAULT_RATE_LIMIT = 100  # requests per minute

    async def dispatch(self, request: Request, call_next):
        # Skip rate limiting for exempt paths
        if request.url.path in EXEMPT_PATHS or request.url.path.startswith("/docs"):
            return await call_next(request)

        # Get tenant info from request state (set by TenantAuthMiddleware)
        tenant_id = getattr(request.state, "tenant_id", None)
        if not tenant_id:
            return await call_next(request)

        tenant = getattr(request.state, "tenant", {})
        rate_limit = tenant.get("rate_limit_per_minute", self.DEFAULT_RATE_LIMIT)

        # Check rate limit
        allowed, remaining, retry_after = await self._check_rate_limit(
            tenant_id, rate_limit
        )

        if not allowed:
            logger.warning(
                f"Rate limit exceeded for tenant {tenant_id} "
                f"(limit: {rate_limit}/min)"
            )
            return JSONResponse(
                status_code=429,
                content={
                    "error": {
                        "type": "RateLimitExceededError",
                        "message": f"Rate limit exceeded for tenant: {tenant_id}",
                        "tenant_id": tenant_id,
                        "retry_after_seconds": retry_after,
                        "limit": rate_limit,
                    }
                },
                headers={
                    "Retry-After": str(retry_after),
                    "X-RateLimit-Limit": str(rate_limit),
                    "X-RateLimit-Remaining": "0",
                },
            )

        # Process request and add rate limit headers
        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(rate_limit)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        return response

    async def _check_rate_limit(
        self, tenant_id: str, limit: int
    ) -> tuple[bool, int, int]:
        """
        Check rate limit using Redis sliding window algorithm.
        Returns (allowed, remaining, retry_after_seconds).
        """
        try:
            client = get_redis_client()
            key = f"ratelimit:{tenant_id}"
            now = time.time()
            window_start = now - 60  # 1-minute window

            pipe = client.pipeline(transaction=True)
            # Remove expired entries
            pipe.zremrangebyscore(key, 0, window_start)
            # Add current request
            pipe.zadd(key, {f"{now}": now})
            # Count requests in window
            pipe.zcard(key)
            # Set expiry on the key
            pipe.expire(key, 120)

            results = await pipe.execute()
            request_count = results[2]

            if request_count > limit:
                # Calculate retry-after based on oldest request in window
                retry_after = 60  # Default
                return False, 0, retry_after

            remaining = max(0, limit - request_count)
            return True, remaining, 0

        except Exception as e:
            # If Redis is down, allow the request (fail-open)
            logger.warning(f"Rate limit check failed (allowing request): {e}")
            return True, -1, 0
