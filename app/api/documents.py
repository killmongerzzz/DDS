"""
Document CRUD API endpoints.
"""

from fastapi import APIRouter, Request, Query
from typing import Optional

from app.models.document import (
    DocumentCreate, DocumentResponse, DocumentIndexStatus,
    BulkIndexRequest, BulkIndexResponse,
)
from app.services import document_service

router = APIRouter(prefix="/api/v1", tags=["Documents"])


@router.post(
    "/documents",
    response_model=DocumentIndexStatus,
    status_code=202,
    summary="Index a new document",
    description="Create and index a new document for the authenticated tenant.",
)
async def create_document(request: Request, body: DocumentCreate):
    """
    Index a new document. The document is stored in PostgreSQL
    and indexed in Elasticsearch for full-text search.
    """
    tenant_id = request.state.tenant_id

    doc = await document_service.create_document(
        tenant_id=tenant_id,
        title=body.title,
        content=body.content,
        document_type=body.document_type,
        tags=body.tags,
        metadata=body.metadata,
    )

    return DocumentIndexStatus(
        id=doc["id"],
        status="indexed",
        message="Document created and indexed successfully",
    )


@router.get(
    "/documents/{doc_id}",
    summary="Retrieve document details",
    description="Get a document by ID for the authenticated tenant.",
)
async def get_document(request: Request, doc_id: str):
    """Retrieve a single document by its ID."""
    tenant_id = request.state.tenant_id
    doc = await document_service.get_document(tenant_id, doc_id)
    return doc


@router.delete(
    "/documents/{doc_id}",
    status_code=200,
    summary="Remove a document",
    description="Soft-delete a document and remove it from the search index.",
)
async def delete_document(request: Request, doc_id: str):
    """Soft-delete a document."""
    tenant_id = request.state.tenant_id
    await document_service.delete_document(tenant_id, doc_id)
    return {
        "id": doc_id,
        "status": "deleted",
        "message": "Document deleted successfully",
    }


@router.post(
    "/documents/bulk",
    response_model=BulkIndexResponse,
    status_code=202,
    summary="Bulk index documents",
    description="Index multiple documents at once (max 1000 per request).",
)
async def bulk_create_documents(request: Request, body: BulkIndexRequest):
    """Bulk create and index documents."""
    tenant_id = request.state.tenant_id
    doc_ids = []

    for doc_data in body.documents:
        doc = await document_service.create_document(
            tenant_id=tenant_id,
            title=doc_data.title,
            content=doc_data.content,
            document_type=doc_data.document_type,
            tags=doc_data.tags,
            metadata=doc_data.metadata,
        )
        doc_ids.append(doc["id"])

    return BulkIndexResponse(
        queued=len(doc_ids),
        message=f"Successfully indexed {len(doc_ids)} documents",
        document_ids=doc_ids,
    )
