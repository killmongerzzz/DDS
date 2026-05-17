"""
Pydantic models for Document resources.
"""

from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


class DocumentCreate(BaseModel):
    """Request model for creating a new document."""

    title: str = Field(..., min_length=1, max_length=512, description="Document title")
    content: str = Field(..., min_length=1, description="Full document content")
    document_type: str = Field(
        default="general",
        max_length=64,
        description="Document type (e.g., contract, memo, report)",
    )
    tags: list[str] = Field(default_factory=list, description="List of tags")
    metadata: dict = Field(
        default_factory=dict,
        description="Arbitrary metadata (author, department, etc.)",
    )


class DocumentResponse(BaseModel):
    """Response model for a single document."""

    id: str
    tenant_id: str
    title: str
    content: str
    document_type: str
    tags: list[str]
    metadata: dict
    status: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class DocumentSummary(BaseModel):
    """Lightweight document representation for listing/search results."""

    id: str
    title: str
    document_type: str
    tags: list[str]
    score: Optional[float] = None
    highlights: Optional[dict[str, list[str]]] = None
    created_at: datetime

    class Config:
        from_attributes = True


class DocumentIndexStatus(BaseModel):
    """Response model for async document indexing."""

    id: str
    status: str = "indexing"
    message: str = "Document queued for indexing"


class BulkIndexRequest(BaseModel):
    """Request model for bulk document indexing."""

    documents: list[DocumentCreate] = Field(
        ..., min_length=1, max_length=1000, description="List of documents to index"
    )


class BulkIndexResponse(BaseModel):
    """Response model for bulk indexing."""

    queued: int
    message: str
    document_ids: list[str]
