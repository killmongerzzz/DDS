"""
Document service — orchestrates business logic across ES, PostgreSQL, and Redis.
"""

import uuid
import logging
from typing import Optional
from datetime import datetime

from app.services import elasticsearch_service as es_svc
from app.services import cache_service as cache_svc
from app.services import tenant_service as tenant_svc
from app.utils.exceptions import DocumentNotFoundError, DocumentQuotaExceededError

logger = logging.getLogger(__name__)


def generate_doc_id() -> str:
    """Generate a unique document ID."""
    return f"doc_{uuid.uuid4().hex[:16]}"


async def create_document(
    tenant_id: str, title: str, content: str,
    document_type: str = "general", tags: list[str] = None, metadata: dict = None,
) -> dict:
    """
    Create a new document: insert into PG, index in ES, invalidate cache.
    Uses synchronous indexing for prototype simplicity.
    """
    doc_id = generate_doc_id()

    # Check tenant quota
    tenant = await tenant_svc.validate_tenant(tenant_id)
    if tenant:
        count = await tenant_svc.get_tenant_document_count(tenant_id)
        if count >= tenant["max_documents"]:
            raise DocumentQuotaExceededError(tenant_id, tenant["max_documents"])

    # 1. Insert into PostgreSQL (source of truth)
    doc = await tenant_svc.insert_document(
        doc_id=doc_id, tenant_id=tenant_id, title=title, content=content,
        document_type=document_type, tags=tags, metadata=metadata,
    )

    # 2. Index in Elasticsearch
    try:
        await es_svc.index_document(
            tenant_id=tenant_id, doc_id=doc_id,
            document={
                "title": title, "content": content,
                "document_type": document_type, "tags": tags or [],
                "metadata": metadata or {},
                "created_at": doc["created_at"].isoformat() if isinstance(doc["created_at"], datetime) else doc["created_at"],
            },
        )
        await tenant_svc.mark_document_indexed(doc_id)
    except Exception as e:
        logger.error(f"Failed to index document {doc_id} in ES: {e}")
        # Document is still in PG — can be re-indexed later

    # 3. Invalidate search cache for this tenant
    await cache_svc.invalidate_tenant_search_cache(tenant_id)

    return doc


async def get_document(tenant_id: str, doc_id: str) -> dict:
    """
    Get a document by ID with caching.
    Check cache → PostgreSQL → cache the result.
    """
    # Check cache first
    cached = await cache_svc.get_cached_document(tenant_id, doc_id)
    if cached:
        return cached

    # Fetch from PostgreSQL
    doc = await tenant_svc.get_document(tenant_id, doc_id)
    if not doc:
        raise DocumentNotFoundError(doc_id)

    # Serialize datetimes for caching
    serializable = {**doc}
    for key in ("created_at", "updated_at"):
        if isinstance(serializable.get(key), datetime):
            serializable[key] = serializable[key].isoformat()

    # Cache for next time
    await cache_svc.cache_document(tenant_id, doc_id, serializable)

    return serializable


async def delete_document(tenant_id: str, doc_id: str) -> bool:
    """
    Soft-delete a document: update PG, remove from ES, invalidate caches.
    """
    # Verify document exists
    doc = await tenant_svc.get_document(tenant_id, doc_id)
    if not doc:
        raise DocumentNotFoundError(doc_id)

    # 1. Soft-delete in PostgreSQL
    deleted = await tenant_svc.soft_delete_document(tenant_id, doc_id)
    if not deleted:
        raise DocumentNotFoundError(doc_id)

    # 2. Remove from Elasticsearch
    try:
        await es_svc.delete_document_from_index(tenant_id, doc_id)
    except Exception as e:
        logger.error(f"Failed to delete document {doc_id} from ES: {e}")

    # 3. Invalidate caches
    await cache_svc.invalidate_document_cache(tenant_id, doc_id)
    await cache_svc.invalidate_tenant_search_cache(tenant_id)

    return True


async def search_documents(
    tenant_id: str, query: str,
    document_type: Optional[str] = None, tags: Optional[list[str]] = None,
    date_from: Optional[datetime] = None, date_to: Optional[datetime] = None,
    from_: int = 0, size: int = 10,
    sort_by: str = "relevance", sort_order: str = "desc",
    fuzziness: str = "AUTO", highlight: bool = True,
) -> dict:
    """
    Search documents with caching.
    Check cache → Elasticsearch → cache the result.
    """
    # Build cache key
    cache_key = es_svc.get_cache_key_for_search(
        tenant_id, q=query, type=document_type, tags=str(tags),
        date_from=str(date_from), date_to=str(date_to),
        from_=from_, size=size, sort_by=sort_by, sort_order=sort_order,
    )

    # Check cache
    cached = await cache_svc.get_cached(cache_key)
    if cached:
        cached["_cached"] = True
        return cached

    # Execute search
    results = await es_svc.search_documents(
        tenant_id=tenant_id, query=query,
        document_type=document_type, tags=tags,
        date_from=date_from, date_to=date_to,
        from_=from_, size=size,
        sort_by=sort_by, sort_order=sort_order,
        fuzziness=fuzziness, highlight=highlight,
    )

    # Cache results
    await cache_svc.set_cached(cache_key, results)

    return results
