"""
Redis-based caching service.
Provides query result caching, document caching, and cache invalidation.
"""

import json
import logging
from typing import Optional

import redis.asyncio as redis

from app.config import get_settings

logger = logging.getLogger(__name__)

# Singleton Redis client
_redis_client: Optional[redis.Redis] = None


def get_redis_client() -> redis.Redis:
    """Get or create the Redis async client."""
    global _redis_client
    if _redis_client is None:
        settings = get_settings()
        _redis_client = redis.from_url(
            settings.REDIS_URL,
            decode_responses=True,
            socket_connect_timeout=5,
            socket_timeout=5,
        )
    return _redis_client


async def close_redis_client():
    """Close the Redis client connection."""
    global _redis_client
    if _redis_client is not None:
        await _redis_client.aclose()
        _redis_client = None


# ============================================
# Cache Operations
# ============================================


async def get_cached(key: str) -> Optional[dict]:
    """
    Retrieve a cached value by key.
    Returns None on cache miss or error.
    """
    try:
        client = get_redis_client()
        data = await client.get(key)
        if data:
            logger.debug(f"Cache HIT: {key}")
            return json.loads(data)
        logger.debug(f"Cache MISS: {key}")
        return None
    except Exception as e:
        logger.warning(f"Cache get error for {key}: {e}")
        return None


async def set_cached(key: str, value: dict, ttl: Optional[int] = None):
    """
    Store a value in cache with optional TTL.
    Fails silently on error (cache is non-critical).
    """
    try:
        client = get_redis_client()
        settings = get_settings()
        ttl = ttl or settings.CACHE_TTL_SECONDS
        await client.set(key, json.dumps(value, default=str), ex=ttl)
        logger.debug(f"Cache SET: {key} (TTL: {ttl}s)")
    except Exception as e:
        logger.warning(f"Cache set error for {key}: {e}")


async def invalidate_cache(pattern: str):
    """
    Invalidate all cache keys matching a pattern.
    Uses SCAN to avoid blocking Redis on large key sets.
    """
    try:
        client = get_redis_client()
        cursor = 0
        deleted = 0
        while True:
            cursor, keys = await client.scan(cursor=cursor, match=pattern, count=100)
            if keys:
                await client.delete(*keys)
                deleted += len(keys)
            if cursor == 0:
                break
        if deleted > 0:
            logger.info(f"Invalidated {deleted} cache keys matching: {pattern}")
    except Exception as e:
        logger.warning(f"Cache invalidation error for {pattern}: {e}")


async def invalidate_tenant_search_cache(tenant_id: str):
    """Invalidate all search caches for a tenant."""
    await invalidate_cache(f"search:*")


async def invalidate_document_cache(tenant_id: str, doc_id: str):
    """Invalidate cache for a specific document."""
    key = f"doc:{tenant_id}:{doc_id}"
    try:
        client = get_redis_client()
        await client.delete(key)
        logger.debug(f"Invalidated document cache: {key}")
    except Exception as e:
        logger.warning(f"Cache invalidation error for {key}: {e}")


# ============================================
# Document Cache
# ============================================


async def get_cached_document(tenant_id: str, doc_id: str) -> Optional[dict]:
    """Get a cached document by tenant and document ID."""
    key = f"doc:{tenant_id}:{doc_id}"
    return await get_cached(key)


async def cache_document(tenant_id: str, doc_id: str, document: dict):
    """Cache a document with the document-specific TTL."""
    settings = get_settings()
    key = f"doc:{tenant_id}:{doc_id}"
    await set_cached(key, document, ttl=settings.CACHE_DOCUMENT_TTL_SECONDS)


# ============================================
# Health Check
# ============================================


async def check_redis_health() -> dict:
    """Check Redis connection health."""
    try:
        client = get_redis_client()
        info = await client.info("server")
        return {
            "status": "healthy",
            "version": info.get("redis_version", "unknown"),
        }
    except Exception as e:
        return {"status": "unhealthy", "error": str(e)}
