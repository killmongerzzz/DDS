"""
Search API endpoint with full-text search, fuzzy matching, facets, and highlighting.
"""

from fastapi import APIRouter, Request, Query
from typing import Optional
from datetime import datetime

from app.models.search import SearchResponse, SearchHit, SearchFacets, FacetBucket
from app.services import document_service

router = APIRouter(prefix="/api/v1", tags=["Search"])


@router.get(
    "/search",
    response_model=SearchResponse,
    summary="Search documents",
    description=(
        "Full-text search across documents for the authenticated tenant. "
        "Supports fuzzy matching, faceted search, highlighting, and filtering."
    ),
)
async def search_documents(
    request: Request,
    q: str = Query(..., min_length=1, max_length=500, description="Search query"),
    document_type: Optional[str] = Query(None, alias="type", description="Filter by document type"),
    tags: Optional[str] = Query(None, description="Comma-separated tags to filter by"),
    date_from: Optional[datetime] = Query(None, description="Filter from date (ISO 8601)"),
    date_to: Optional[datetime] = Query(None, description="Filter to date (ISO 8601)"),
    from_: int = Query(0, ge=0, alias="from", description="Pagination offset"),
    size: int = Query(10, ge=1, le=100, description="Results per page"),
    sort_by: str = Query("relevance", description="Sort by: relevance, created_at, title"),
    sort_order: str = Query("desc", description="Sort order: asc or desc"),
    fuzziness: str = Query("AUTO", description="Fuzziness: AUTO, 0, 1, 2"),
    highlight: bool = Query(True, description="Enable search highlighting"),
):
    """
    Execute a full-text search with relevance ranking.

    Features:
    - BM25 relevance scoring with field boosting (title 3x, tags 2x)
    - Fuzzy matching for typo tolerance
    - Faceted search results (by document_type and tags)
    - Search term highlighting in results
    - Filter by document_type, tags, and date range
    """
    tenant_id = request.state.tenant_id

    # Parse comma-separated tags
    tag_list = [t.strip() for t in tags.split(",")] if tags else None

    results = await document_service.search_documents(
        tenant_id=tenant_id,
        query=q,
        document_type=document_type,
        tags=tag_list,
        date_from=date_from,
        date_to=date_to,
        from_=from_,
        size=size,
        sort_by=sort_by,
        sort_order=sort_order,
        fuzziness=fuzziness,
        highlight=highlight,
    )

    # Build response
    search_hits = [
        SearchHit(
            id=hit["id"],
            title=hit["title"],
            document_type=hit["document_type"],
            tags=hit["tags"],
            score=hit["score"],
            highlights=hit.get("highlights"),
            metadata=hit.get("metadata", {}),
            created_at=hit.get("created_at"),
        )
        for hit in results["results"]
    ]

    facets = SearchFacets(
        document_type=[
            FacetBucket(key=b["key"], count=b["count"])
            for b in results["facets"].get("document_type", [])
        ],
        tags=[
            FacetBucket(key=b["key"], count=b["count"])
            for b in results["facets"].get("tags", [])
        ],
    )

    total = results["total"]
    has_more = (from_ + size) < total

    return SearchResponse(
        total=total,
        took_ms=results["took_ms"],
        query=q,
        results=search_hits,
        facets=facets,
        **{"from": from_},
        size=size,
        has_more=has_more,
    )
