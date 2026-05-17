"""
Elasticsearch service for index management and search operations.
Handles per-tenant index creation, document indexing, and full-text search.
"""

import logging
import hashlib
from typing import Optional
from datetime import datetime

from elasticsearch import AsyncElasticsearch, NotFoundError as ESNotFoundError
from elasticsearch.helpers import async_bulk

from app.config import get_settings

logger = logging.getLogger(__name__)

# Singleton ES client
_es_client: Optional[AsyncElasticsearch] = None


def get_es_client() -> AsyncElasticsearch:
    """Get or create the Elasticsearch async client."""
    global _es_client
    if _es_client is None:
        settings = get_settings()
        _es_client = AsyncElasticsearch(
            hosts=[settings.ELASTICSEARCH_URL],
            request_timeout=settings.ES_REQUEST_TIMEOUT,
            max_retries=settings.ES_MAX_RETRIES,
            retry_on_timeout=True,
        )
    return _es_client


async def close_es_client():
    """Close the Elasticsearch client connection."""
    global _es_client
    if _es_client is not None:
        await _es_client.close()
        _es_client = None


# ============================================
# Index Management
# ============================================

# Elasticsearch mapping optimized for full-text search
DOCUMENT_MAPPING = {
    "settings": {
        "number_of_shards": 1,
        "number_of_replicas": 0,
        "analysis": {
            "analyzer": {
                "content_analyzer": {
                    "type": "custom",
                    "tokenizer": "standard",
                    "filter": [
                        "lowercase",
                        "stop",
                        "snowball",
                        "word_delimiter_graph",
                    ],
                },
                "title_analyzer": {
                    "type": "custom",
                    "tokenizer": "standard",
                    "filter": ["lowercase", "stop"],
                },
            }
        },
        "index": {
            "refresh_interval": "1s",
        },
    },
    "mappings": {
        "properties": {
            "doc_id": {"type": "keyword"},
            "tenant_id": {"type": "keyword"},
            "title": {
                "type": "text",
                "analyzer": "title_analyzer",
                "fields": {
                    "keyword": {"type": "keyword"},
                    "suggest": {
                        "type": "text",
                        "analyzer": "simple",
                    },
                },
            },
            "content": {
                "type": "text",
                "analyzer": "content_analyzer",
                "term_vector": "with_positions_offsets",
            },
            "document_type": {"type": "keyword"},
            "tags": {"type": "keyword"},
            "metadata": {
                "type": "object",
                "enabled": True,
            },
            "status": {"type": "keyword"},
            "created_at": {"type": "date"},
            "updated_at": {"type": "date"},
        }
    },
}


async def ensure_tenant_index(tenant_id: str) -> bool:
    """
    Create the Elasticsearch index for a tenant if it doesn't exist.
    Returns True if created, False if already exists.
    """
    client = get_es_client()
    settings = get_settings()
    index_name = settings.get_tenant_index(tenant_id)

    exists = await client.indices.exists(index=index_name)
    if not exists:
        logger.info(f"Creating ES index: {index_name}")
        await client.indices.create(index=index_name, body=DOCUMENT_MAPPING)
        return True
    return False


async def check_es_health() -> dict:
    """Check Elasticsearch cluster health."""
    try:
        client = get_es_client()
        health = await client.cluster.health()
        return {
            "status": "healthy" if health["status"] in ("green", "yellow") else "unhealthy",
            "cluster_name": health["cluster_name"],
            "cluster_status": health["status"],
            "number_of_nodes": health["number_of_nodes"],
        }
    except Exception as e:
        return {"status": "unhealthy", "error": str(e)}


# ============================================
# Document Indexing
# ============================================


async def index_document(tenant_id: str, doc_id: str, document: dict) -> bool:
    """
    Index a single document into the tenant's ES index.
    """
    client = get_es_client()
    settings = get_settings()
    index_name = settings.get_tenant_index(tenant_id)

    await ensure_tenant_index(tenant_id)

    doc_body = {
        "doc_id": doc_id,
        "tenant_id": tenant_id,
        "title": document["title"],
        "content": document["content"],
        "document_type": document.get("document_type", "general"),
        "tags": document.get("tags", []),
        "metadata": document.get("metadata", {}),
        "status": "active",
        "created_at": document.get("created_at", datetime.utcnow().isoformat()),
        "updated_at": datetime.utcnow().isoformat(),
    }

    await client.index(index=index_name, id=doc_id, document=doc_body, refresh="wait_for")
    logger.info(f"Indexed document {doc_id} in {index_name}")
    return True


async def bulk_index_documents(tenant_id: str, documents: list[dict]) -> dict:
    """
    Bulk index multiple documents into the tenant's ES index.
    Returns stats on success/failure counts.
    """
    client = get_es_client()
    settings = get_settings()
    index_name = settings.get_tenant_index(tenant_id)

    await ensure_tenant_index(tenant_id)

    actions = []
    for doc in documents:
        action = {
            "_index": index_name,
            "_id": doc["id"],
            "_source": {
                "doc_id": doc["id"],
                "tenant_id": tenant_id,
                "title": doc["title"],
                "content": doc["content"],
                "document_type": doc.get("document_type", "general"),
                "tags": doc.get("tags", []),
                "metadata": doc.get("metadata", {}),
                "status": "active",
                "created_at": doc.get("created_at", datetime.utcnow().isoformat()),
                "updated_at": datetime.utcnow().isoformat(),
            },
        }
        actions.append(action)

    success, errors = await async_bulk(client, actions, raise_on_error=False)
    logger.info(f"Bulk indexed {success} documents in {index_name}, errors: {len(errors) if errors else 0}")
    return {"success": success, "errors": len(errors) if errors else 0}


async def delete_document_from_index(tenant_id: str, doc_id: str) -> bool:
    """Delete a document from the tenant's ES index."""
    client = get_es_client()
    settings = get_settings()
    index_name = settings.get_tenant_index(tenant_id)

    try:
        await client.delete(index=index_name, id=doc_id, refresh="wait_for")
        logger.info(f"Deleted document {doc_id} from {index_name}")
        return True
    except ESNotFoundError:
        logger.warning(f"Document {doc_id} not found in {index_name} for deletion")
        return False


# ============================================
# Search Operations
# ============================================


def build_search_query(
    query: str,
    document_type: Optional[str] = None,
    tags: Optional[list[str]] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    fuzziness: str = "AUTO",
) -> dict:
    """
    Build an Elasticsearch query with multi-match, filters, and fuzzy support.
    Uses a bool query with must (relevance) and filter (exact match) clauses.
    """
    # Multi-match for relevance across title and content
    must_clause = {
        "multi_match": {
            "query": query,
            "fields": ["title^3", "content", "title.suggest^2", "tags^2"],
            "type": "best_fields",
            "fuzziness": fuzziness,
            "prefix_length": 2,
            "minimum_should_match": "75%",
        }
    }

    # Filters
    filter_clauses = [{"term": {"status": "active"}}]

    if document_type:
        filter_clauses.append({"term": {"document_type": document_type}})

    if tags:
        filter_clauses.append({"terms": {"tags": tags}})

    if date_from or date_to:
        date_range = {}
        if date_from:
            date_range["gte"] = date_from.isoformat()
        if date_to:
            date_range["lte"] = date_to.isoformat()
        filter_clauses.append({"range": {"created_at": date_range}})

    return {
        "bool": {
            "must": [must_clause],
            "filter": filter_clauses,
        }
    }


async def search_documents(
    tenant_id: str,
    query: str,
    document_type: Optional[str] = None,
    tags: Optional[list[str]] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    from_: int = 0,
    size: int = 10,
    sort_by: str = "relevance",
    sort_order: str = "desc",
    fuzziness: str = "AUTO",
    highlight: bool = True,
) -> dict:
    """
    Execute a full-text search against a tenant's index.
    Returns results with highlights, facets, and metadata.
    """
    client = get_es_client()
    settings = get_settings()
    index_name = settings.get_tenant_index(tenant_id)

    # Check if index exists
    exists = await client.indices.exists(index=index_name)
    if not exists:
        return {
            "total": 0,
            "took_ms": 0,
            "results": [],
            "facets": {"document_type": [], "tags": []},
        }

    # Build query
    es_query = build_search_query(
        query=query,
        document_type=document_type,
        tags=tags,
        date_from=date_from,
        date_to=date_to,
        fuzziness=fuzziness,
    )

    # Build sort
    sort_config = []
    if sort_by == "relevance":
        sort_config.append("_score")
    elif sort_by == "created_at":
        sort_config.append({"created_at": {"order": sort_order}})
    elif sort_by == "title":
        sort_config.append({"title.keyword": {"order": sort_order}})

    # Build request body
    body = {
        "query": es_query,
        "from": from_,
        "size": size,
        "sort": sort_config,
        "track_total_hits": True,
        # Aggregations for faceted search
        "aggs": {
            "document_types": {
                "terms": {"field": "document_type", "size": 20}
            },
            "tag_facets": {
                "terms": {"field": "tags", "size": 30}
            },
        },
    }

    # Highlighting
    if highlight:
        body["highlight"] = {
            "pre_tags": ["<em>"],
            "post_tags": ["</em>"],
            "fields": {
                "content": {
                    "fragment_size": 200,
                    "number_of_fragments": 3,
                },
                "title": {
                    "fragment_size": 200,
                    "number_of_fragments": 1,
                },
            },
        }

    # Execute search
    response = await client.search(index=index_name, body=body)

    # Parse results
    hits = response["hits"]["hits"]
    total = response["hits"]["total"]["value"]
    took = response["took"]

    results = []
    for hit in hits:
        source = hit["_source"]
        result = {
            "id": source.get("doc_id", hit["_id"]),
            "title": source["title"],
            "document_type": source.get("document_type", "general"),
            "tags": source.get("tags", []),
            "score": round(hit["_score"], 2) if hit["_score"] else 0,
            "metadata": source.get("metadata", {}),
            "created_at": source.get("created_at"),
        }

        # Add highlights
        if highlight and "highlight" in hit:
            result["highlights"] = {
                field: fragments
                for field, fragments in hit["highlight"].items()
            }
        else:
            result["highlights"] = None

        results.append(result)

    # Parse facets
    facets = {"document_type": [], "tags": []}
    if "aggregations" in response:
        aggs = response["aggregations"]
        if "document_types" in aggs:
            facets["document_type"] = [
                {"key": bucket["key"], "count": bucket["doc_count"]}
                for bucket in aggs["document_types"]["buckets"]
            ]
        if "tag_facets" in aggs:
            facets["tags"] = [
                {"key": bucket["key"], "count": bucket["doc_count"]}
                for bucket in aggs["tag_facets"]["buckets"]
            ]

    return {
        "total": total,
        "took_ms": took,
        "results": results,
        "facets": facets,
    }


def get_cache_key_for_search(tenant_id: str, **params) -> str:
    """Generate a deterministic cache key for a search query."""
    param_str = f"{tenant_id}:" + ":".join(f"{k}={v}" for k, v in sorted(params.items()) if v is not None)
    return f"search:{hashlib.md5(param_str.encode()).hexdigest()}"
