"""
Pydantic models for Search request and response.
"""

from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


class SearchRequest(BaseModel):
    """Search query parameters."""

    q: str = Field(..., min_length=1, max_length=500, description="Search query string")
    document_type: Optional[str] = Field(None, description="Filter by document type")
    tags: Optional[list[str]] = Field(None, description="Filter by tags")
    date_from: Optional[datetime] = Field(None, description="Filter from date")
    date_to: Optional[datetime] = Field(None, description="Filter to date")
    from_: int = Field(default=0, ge=0, alias="from", description="Pagination offset")
    size: int = Field(default=10, ge=1, le=100, description="Page size")
    sort_by: str = Field(
        default="relevance",
        description="Sort field: relevance, created_at, title",
    )
    sort_order: str = Field(default="desc", description="Sort order: asc or desc")
    fuzziness: str = Field(
        default="AUTO", description="Fuzziness level: AUTO, 0, 1, 2"
    )
    highlight: bool = Field(default=True, description="Enable search highlighting")


class SearchHit(BaseModel):
    """A single search result."""

    id: str
    title: str
    document_type: str
    tags: list[str]
    score: float
    highlights: Optional[dict[str, list[str]]] = None
    metadata: dict = Field(default_factory=dict)
    created_at: Optional[datetime] = None


class FacetBucket(BaseModel):
    """A single facet bucket."""

    key: str
    count: int


class SearchFacets(BaseModel):
    """Faceted search results."""

    document_type: list[FacetBucket] = Field(default_factory=list)
    tags: list[FacetBucket] = Field(default_factory=list)


class SearchResponse(BaseModel):
    """Full search response with results, facets, and metadata."""

    total: int
    took_ms: int
    query: str
    results: list[SearchHit]
    facets: SearchFacets = Field(default_factory=SearchFacets)
    from_: int = Field(alias="from", default=0)
    size: int
    has_more: bool = False
