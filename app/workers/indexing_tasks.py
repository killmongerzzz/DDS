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
        loop.close()
