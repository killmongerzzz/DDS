import os
import json
from fastapi import APIRouter, Request, Query, UploadFile, File, Form
from typing import Optional

from app.models.document import (
    DocumentCreate, DocumentResponse, DocumentIndexStatus,
    BulkIndexRequest, BulkIndexResponse,
)
from app.services import document_service, tenant_service
from app.config import get_settings
from app.workers.indexing_tasks import ingest_local_document_to_s3_task
from app.utils.exceptions import DocumentQuotaExceededError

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


@router.post(
    "/documents/upload",
    status_code=202,
    summary="Upload and ingest a document file",
    description=(
        "Upload a document file (PDF, TXT, etc.). The file is saved locally "
        "inside the repository first, and a Redis queue background job is triggered "
        "to ingest it to S3, parse its content, and index it."
    ),
)
async def upload_document(
    request: Request,
    file: UploadFile = File(..., description="Document file to upload"),
    title: str = Form(..., description="Document title"),
    document_type: str = Form("general", description="Document type (e.g., contract, memo)"),
    tags: Optional[str] = Form(None, description="Comma-separated tags list"),
    metadata: Optional[str] = Form(None, description="JSON-serialized metadata string"),
):
    """
    Upload a document file. The file is saved locally to a repository folder
    first, and then ingested to S3 and indexed via local Redis Queue.
    """
    tenant_id = request.state.tenant_id
    
    # 1. Validate tenant quota
    tenant = request.state.tenant
    count = await tenant_service.get_tenant_document_count(tenant_id)
    if count >= tenant["max_documents"]:
        raise DocumentQuotaExceededError(tenant_id, tenant["max_documents"])
        
    # 2. Parse tags and metadata
    parsed_tags = [t.strip() for t in tags.split(",")] if tags else []
    parsed_metadata = {}
    if metadata:
        try:
            parsed_metadata = json.loads(metadata)
        except Exception:
            parsed_metadata = {"raw_metadata": metadata}
            
    # 3. Generate dynamic unique doc_id
    doc_id = document_service.generate_doc_id()
    
    # 4. Create local folder in repository inside the workspace/data/local_storage
    settings = get_settings()
    local_dir = os.path.join(settings.S3_LOCAL_STORAGE_DIR, tenant_id)
    os.makedirs(local_dir, exist_ok=True)
    
    filename = file.filename or f"uploaded_file_{doc_id}"
    clean_filename = "".join(c if c.isalnum() or c in "._-" else "_" for c in filename)
    local_filename = f"{doc_id}_{clean_filename}"
    local_filepath = os.path.join(local_dir, local_filename)
    
    # 5. Save the file locally using chunks to avoid reading the whole file in memory
    try:
        with open(local_filepath, "wb") as buffer:
            while chunk := await file.read(1024 * 1024):  # 1MB chunk
                buffer.write(chunk)
    except Exception as e:
        if os.path.exists(local_filepath):
            os.remove(local_filepath)
        return {
            "error": "Failed to save uploaded file locally.",
            "details": str(e)
        }
        
    # 6. Add record to PostgreSQL with 'pending_ingestion' status and empty content placeholder
    doc = await tenant_service.insert_document(
        doc_id=doc_id,
        tenant_id=tenant_id,
        title=title,
        content="[Pending Ingestion & Extraction]",
        document_type=document_type,
        tags=parsed_tags,
        metadata=parsed_metadata,
        status="pending_ingestion",
    )
    
    # 7. Queue the S3 Ingestion background job via Redis Queue (Celery)
    ingest_local_document_to_s3_task.delay(
        tenant_id=tenant_id,
        doc_id=doc_id,
        local_filepath=local_filepath,
        filename=filename,
    )
    
    return {
        "id": doc_id,
        "status": "pending_ingestion",
        "message": "Document file successfully uploaded locally. S3 ingestion and indexing queued.",
        "local_path": local_filepath,
        "filename": filename,
    }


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
