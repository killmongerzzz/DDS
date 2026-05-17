"""
Tenant service for multi-tenancy support.
Handles tenant validation, configuration, and isolation.
"""

import json
import logging
from typing import Optional

import asyncpg

from app.config import get_settings

logger = logging.getLogger(__name__)

_pg_pool: Optional[asyncpg.Pool] = None


async def get_pg_pool() -> asyncpg.Pool:
    """Get or create the PostgreSQL connection pool."""
    global _pg_pool
    if _pg_pool is None:
        settings = get_settings()
        _pg_pool = await asyncpg.create_pool(
            host=settings.POSTGRES_HOST,
            port=settings.POSTGRES_PORT,
            database=settings.POSTGRES_DB,
            user=settings.POSTGRES_USER,
            password=settings.POSTGRES_PASSWORD,
            min_size=5,
            max_size=20,
            command_timeout=30,
        )
    return _pg_pool


async def close_pg_pool():
    """Close the PostgreSQL connection pool."""
    global _pg_pool
    if _pg_pool is not None:
        await _pg_pool.close()
        _pg_pool = None


async def validate_tenant(tenant_id: str) -> Optional[dict]:
    """Validate that a tenant exists and is active."""
    pool = await get_pg_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT id, name, rate_limit_per_minute, max_documents, is_active "
            "FROM tenants WHERE id = $1 AND is_active = true",
            tenant_id,
        )
        return dict(row) if row else None


async def get_all_tenants() -> list[dict]:
    """Get all active tenants."""
    pool = await get_pg_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT id, name, rate_limit_per_minute, max_documents "
            "FROM tenants WHERE is_active = true"
        )
        return [dict(row) for row in rows]


async def get_tenant_document_count(tenant_id: str) -> int:
    """Get the number of active documents for a tenant."""
    pool = await get_pg_pool()
    async with pool.acquire() as conn:
        count = await conn.fetchval(
            "SELECT COUNT(*) FROM documents WHERE tenant_id = $1 AND status = 'active'",
            tenant_id,
        )
        return count or 0


async def insert_document(
    doc_id: str, tenant_id: str, title: str, content: str,
    document_type: str = "general", tags: list[str] = None, metadata: dict = None,
    status: str = "active",
) -> dict:
    """Insert a document record into PostgreSQL with optional custom status."""
    pool = await get_pg_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "INSERT INTO documents (id, tenant_id, title, content, document_type, tags, metadata, status) "
            "VALUES ($1, $2, $3, $4, $5, $6, $7, $8) "
            "RETURNING id, tenant_id, title, content, document_type, tags, metadata, status, created_at, updated_at",
            doc_id, tenant_id, title, content, document_type,
            tags or [], json.dumps(metadata or {}), status,
        )
        result = dict(row)
        if isinstance(result.get("metadata"), str):
            result["metadata"] = json.loads(result["metadata"])
        return result


async def get_document(tenant_id: str, doc_id: str) -> Optional[dict]:
    """Get a document by ID, scoped to the tenant."""
    pool = await get_pg_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT id, tenant_id, title, content, document_type, tags, metadata, "
            "status, created_at, updated_at FROM documents "
            "WHERE id = $1 AND tenant_id = $2 AND status = 'active'",
            doc_id, tenant_id,
        )
        if row:
            result = dict(row)
            if isinstance(result.get("metadata"), str):
                result["metadata"] = json.loads(result["metadata"])
            return result
        return None


async def get_document_any_status(tenant_id: str, doc_id: str) -> Optional[dict]:
    """Get a document by ID with any status (e.g. pending_ingestion)."""
    pool = await get_pg_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT id, tenant_id, title, content, document_type, tags, metadata, "
            "status, created_at, updated_at FROM documents "
            "WHERE id = $1 AND tenant_id = $2",
            doc_id, tenant_id,
        )
        if row:
            result = dict(row)
            if isinstance(result.get("metadata"), str):
                result["metadata"] = json.loads(result["metadata"])
            return result
        return None


async def soft_delete_document(tenant_id: str, doc_id: str) -> bool:
    """Soft-delete a document."""
    pool = await get_pg_pool()
    async with pool.acquire() as conn:
        result = await conn.execute(
            "UPDATE documents SET status = 'deleted', deleted_at = NOW() "
            "WHERE id = $1 AND tenant_id = $2 AND status = 'active'",
            doc_id, tenant_id,
        )
        return result == "UPDATE 1"


async def mark_document_indexed(doc_id: str) -> bool:
    """Mark a document as indexed in Elasticsearch."""
    pool = await get_pg_pool()
    async with pool.acquire() as conn:
        result = await conn.execute(
            "UPDATE documents SET es_indexed = true WHERE id = $1", doc_id,
        )
        return result == "UPDATE 1"


async def update_document_after_ingestion(
    doc_id: str, content: str, status: str, metadata: dict
) -> bool:
    """Update document content, status, and metadata after S3 ingestion."""
    pool = await get_pg_pool()
    async with pool.acquire() as conn:
        result = await conn.execute(
            "UPDATE documents SET content = $1, status = $2, metadata = $3, updated_at = NOW() "
            "WHERE id = $4",
            content, status, json.dumps(metadata), doc_id,
        )
        return result == "UPDATE 1"


async def check_pg_health() -> dict:
    """Check PostgreSQL connection health."""
    try:
        pool = await get_pg_pool()
        async with pool.acquire() as conn:
            version = await conn.fetchval("SELECT version()")
            return {
                "status": "healthy",
                "version": version.split(",")[0] if version else "unknown",
                "pool_size": pool.get_size(),
            }
    except Exception as e:
        return {"status": "unhealthy", "error": str(e)}
