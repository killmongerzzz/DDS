"""
Custom exception classes and FastAPI exception handlers.
"""

from fastapi import Request
from fastapi.responses import JSONResponse
from typing import Optional


class DocSearchException(Exception):
    """Base exception for the document search service."""

    def __init__(self, message: str, status_code: int = 500, detail: Optional[dict] = None):
        self.message = message
        self.status_code = status_code
        self.detail = detail or {}
        super().__init__(self.message)


class DocumentNotFoundError(DocSearchException):
    """Raised when a document is not found."""

    def __init__(self, document_id: str):
        super().__init__(
            message=f"Document not found: {document_id}",
            status_code=404,
            detail={"document_id": document_id},
        )


class TenantNotFoundError(DocSearchException):
    """Raised when a tenant is not found or inactive."""

    def __init__(self, tenant_id: str):
        super().__init__(
            message=f"Tenant not found or inactive: {tenant_id}",
            status_code=403,
            detail={"tenant_id": tenant_id},
        )


class TenantHeaderMissingError(DocSearchException):
    """Raised when the X-Tenant-ID header is missing."""

    def __init__(self):
        super().__init__(
            message="Missing required header: X-Tenant-ID",
            status_code=400,
        )


class RateLimitExceededError(DocSearchException):
    """Raised when a tenant exceeds their rate limit."""

    def __init__(self, tenant_id: str, retry_after: int = 60):
        self.retry_after = retry_after
        super().__init__(
            message=f"Rate limit exceeded for tenant: {tenant_id}",
            status_code=429,
            detail={"tenant_id": tenant_id, "retry_after_seconds": retry_after},
        )


class SearchServiceError(DocSearchException):
    """Raised when Elasticsearch encounters an error."""

    def __init__(self, message: str):
        super().__init__(
            message=f"Search service error: {message}",
            status_code=503,
        )


class DocumentQuotaExceededError(DocSearchException):
    """Raised when a tenant exceeds their document quota."""

    def __init__(self, tenant_id: str, max_documents: int):
        super().__init__(
            message=f"Document quota exceeded for tenant {tenant_id} (max: {max_documents})",
            status_code=429,
            detail={"tenant_id": tenant_id, "max_documents": max_documents},
        )


# ============================================
# FastAPI Exception Handlers
# ============================================

async def docsearch_exception_handler(request: Request, exc: DocSearchException):
    """Handle all DocSearch custom exceptions."""
    response = {
        "error": {
            "type": type(exc).__name__,
            "message": exc.message,
            **exc.detail,
        }
    }

    headers = {}
    if isinstance(exc, RateLimitExceededError):
        headers["Retry-After"] = str(exc.retry_after)

    return JSONResponse(
        status_code=exc.status_code,
        content=response,
        headers=headers,
    )
