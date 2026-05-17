"""
Celery tasks for async document indexing operations.
"""

import logging
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(bind=True, max_retries=3, default_retry_delay=30)
def index_document_task(self, tenant_id: str, doc_id: str, document: dict):
    """
    Async task to index a document in Elasticsearch.
    Used for background processing of large batch imports.
    """
    import asyncio
    from app.services.elasticsearch_service import index_document
    from app.services.tenant_service import mark_document_indexed

    try:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        loop.run_until_complete(index_document(tenant_id, doc_id, document))
        loop.run_until_complete(mark_document_indexed(doc_id))

        logger.info(f"Successfully indexed document {doc_id} for tenant {tenant_id}")
        return {"status": "indexed", "doc_id": doc_id}

    except Exception as exc:
        logger.error(f"Failed to index document {doc_id}: {exc}")
        raise self.retry(exc=exc)
    finally:
        from app.services.tenant_service import close_pg_pool
        if 'loop' in locals() and not loop.is_closed():
            try:
                loop.run_until_complete(close_pg_pool())
            except Exception:
                pass
            loop.close()


@celery_app.task(bind=True, max_retries=3)
def bulk_index_task(self, tenant_id: str, documents: list[dict]):
    """
    Async task to bulk index documents in Elasticsearch.
    """
    import asyncio
    from app.services.elasticsearch_service import bulk_index_documents

    try:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        result = loop.run_until_complete(bulk_index_documents(tenant_id, documents))

        logger.info(
            f"Bulk indexed {result['success']} documents for tenant {tenant_id}"
        )
        return result

    except Exception as exc:
        logger.error(f"Bulk index failed for tenant {tenant_id}: {exc}")
        raise self.retry(exc=exc)
    finally:
        from app.services.tenant_service import close_pg_pool
        if 'loop' in locals() and not loop.is_closed():
            try:
                loop.run_until_complete(close_pg_pool())
            except Exception:
                pass
            loop.close()


@celery_app.task(bind=True, max_retries=3, default_retry_delay=30)
def ingest_local_document_to_s3_task(self, tenant_id: str, doc_id: str, local_filepath: str, filename: str):
    """
    Background task running on local Redis Queue.
    Ingests local file to S3 (handling size constraints), extracts text, and indexes in Elasticsearch.
    """
    import asyncio
    import os
    from app.services.s3_service import upload_document_to_s3
    from app.services.tenant_service import (
        update_document_after_ingestion,
        get_document_any_status,
        mark_document_indexed,
    )
    from app.services.elasticsearch_service import index_document
    from app.services.cache_service import invalidate_tenant_search_cache

    logger.info(f"Starting async ingestion for document {doc_id} (tenant: {tenant_id}) from {local_filepath}")

    # Helper function to extract text
    def extract_text_from_file(filepath: str) -> str:
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                return f.read()
        except UnicodeDecodeError:
            file_size = os.path.getsize(filepath)
            return (
                f"[Binary file extracted] Name: {filename}, Size: {file_size} bytes. "
                f"This document represents a digitalized contract/brief parsed asynchronously via local Redis Queue."
            )
        except Exception as e:
            return f"[Error extracting text from file]: {str(e)}"

    try:
        # 1. Extract content from local file while it is safely in staging
        extracted_content = extract_text_from_file(local_filepath)

        # 2. Ingest the local file to permanent storage (copies file and cleans up staged temporary file)
        upload_result = upload_document_to_s3(tenant_id, doc_id, local_filepath, filename)
        
        # 3. Create event loop to run async database and ES operations
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        # Fetch current document metadata from DB
        db_doc = loop.run_until_complete(get_document_any_status(tenant_id, doc_id))
        if not db_doc:
            raise ValueError(f"Document {doc_id} not found in database.")
            
        # Update metadata with S3 information
        updated_metadata = {
            **(db_doc.get("metadata") or {}),
            "s3_bucket": upload_result.get("bucket"),
            "s3_key": upload_result.get("key"),
            "s3_url": upload_result.get("s3_url"),
            "http_url": upload_result.get("http_url"),
            "storage_provider": upload_result.get("storage_provider"),
            "upload_type": upload_result.get("upload_type"),
            "file_size_bytes": upload_result.get("size_bytes"),
            "filename": filename,
        }
        
        # 4. Update the source of truth database (PostgreSQL) with content, active status and S3 metadata
        loop.run_until_complete(
            update_document_after_ingestion(
                doc_id=doc_id,
                content=extracted_content,
                status="active",
                metadata=updated_metadata,
            )
        )
        
        # 5. Index the extracted document in Elasticsearch for search
        # Staff Architect Constraint: Cap search-indexable content to 10 MB (10,000,000 chars) for JVM stability
        es_indexed_content = extracted_content
        if len(es_indexed_content) > 10_000_000:
            es_indexed_content = es_indexed_content[:10_000_000] + "\n\n[TRUNCATED FOR ES INDEX SIZING CONSTRAINTS]"

        loop.run_until_complete(
            index_document(
                tenant_id=tenant_id,
                doc_id=doc_id,
                document={
                    "title": db_doc["title"],
                    "content": es_indexed_content,
                    "document_type": db_doc.get("document_type", "general"),
                    "tags": db_doc.get("tags") or [],
                    "metadata": updated_metadata,
                    "created_at": db_doc["created_at"].isoformat() if hasattr(db_doc["created_at"], "isoformat") else db_doc["created_at"],
                },
            )
        )
        
        # 6. Mark as indexed in Postgres
        loop.run_until_complete(mark_document_indexed(doc_id))
        
        # 7. Invalidate search cache for this tenant
        loop.run_until_complete(invalidate_tenant_search_cache(tenant_id))
        
        logger.info(f"Successfully finished S3 ingestion and indexing of document {doc_id} for tenant {tenant_id}")
        return {"status": "success", "doc_id": doc_id, "s3_url": upload_result.get("s3_url")}
        
    except Exception as exc:
        logger.error(f"Failed to ingest/index document {doc_id}: {exc}")
        raise self.retry(exc=exc)
    finally:
        from app.services.tenant_service import close_pg_pool
        if 'loop' in locals() and not loop.is_closed():
            try:
                loop.run_until_complete(close_pg_pool())
            except Exception:
                pass
            loop.close()
