"""
Tests for document CRUD endpoints.
"""

import pytest
from unittest.mock import AsyncMock, patch
from datetime import datetime


class TestCreateDocument:
    """Tests for POST /api/v1/documents."""

    def test_create_document_success(self, client, headers):
        """Test successful document creation."""
        mock_doc = {
            "id": "doc_test123",
            "tenant_id": "tenant_acme",
            "title": "Test Document",
            "content": "Test content",
            "document_type": "contract",
            "tags": ["test"],
            "metadata": {},
            "status": "active",
            "created_at": datetime.utcnow(),
            "updated_at": datetime.utcnow(),
        }

        with patch("app.api.documents.document_service.create_document", new_callable=AsyncMock) as mock:
            mock.return_value = mock_doc
            response = client.post(
                "/api/v1/documents",
                json={
                    "title": "Test Document",
                    "content": "Test content for the document",
                    "document_type": "contract",
                    "tags": ["test"],
                },
                headers=headers,
            )

        assert response.status_code == 202
        data = response.json()
        assert data["id"] == "doc_test123"
        assert data["status"] == "indexed"

    def test_create_document_missing_title(self, client, headers):
        """Test validation error for missing title."""
        response = client.post(
            "/api/v1/documents",
            json={"content": "Some content"},
            headers=headers,
        )
        assert response.status_code == 422

    def test_create_document_missing_content(self, client, headers):
        """Test validation error for missing content."""
        response = client.post(
            "/api/v1/documents",
            json={"title": "A Title"},
            headers=headers,
        )
        assert response.status_code == 422

    def test_create_document_no_tenant_header(self, client):
        """Test 400 error when X-Tenant-ID header is missing."""
        response = client.post(
            "/api/v1/documents",
            json={"title": "Test", "content": "Content"},
        )
        assert response.status_code == 400
        assert "TenantHeaderMissingError" in response.json()["error"]["type"]


class TestGetDocument:
    """Tests for GET /api/v1/documents/{id}."""

    def test_get_document_success(self, client, headers):
        """Test successful document retrieval."""
        mock_doc = {
            "id": "doc_test123",
            "tenant_id": "tenant_acme",
            "title": "Test Document",
            "content": "Test content",
            "document_type": "contract",
            "tags": ["test"],
            "metadata": {},
            "status": "active",
            "created_at": "2025-01-01T00:00:00",
            "updated_at": "2025-01-01T00:00:00",
        }

        with patch("app.api.documents.document_service.get_document", new_callable=AsyncMock) as mock:
            mock.return_value = mock_doc
            response = client.get("/api/v1/documents/doc_test123", headers=headers)

        assert response.status_code == 200
        assert response.json()["id"] == "doc_test123"

    def test_get_document_not_found(self, client, headers):
        """Test 404 error for non-existent document."""
        from app.utils.exceptions import DocumentNotFoundError

        with patch("app.api.documents.document_service.get_document", new_callable=AsyncMock) as mock:
            mock.side_effect = DocumentNotFoundError("doc_nonexistent")
            response = client.get("/api/v1/documents/doc_nonexistent", headers=headers)

        assert response.status_code == 404


class TestDeleteDocument:
    """Tests for DELETE /api/v1/documents/{id}."""

    def test_delete_document_success(self, client, headers):
        """Test successful document deletion."""
        with patch("app.api.documents.document_service.delete_document", new_callable=AsyncMock) as mock:
            mock.return_value = True
            response = client.delete("/api/v1/documents/doc_test123", headers=headers)

        assert response.status_code == 200
        assert response.json()["status"] == "deleted"

    def test_delete_document_not_found(self, client, headers):
        """Test 404 error when deleting non-existent document."""
        from app.utils.exceptions import DocumentNotFoundError

        with patch("app.api.documents.document_service.delete_document", new_callable=AsyncMock) as mock:
            mock.side_effect = DocumentNotFoundError("doc_nonexistent")
            response = client.delete("/api/v1/documents/doc_nonexistent", headers=headers)

        assert response.status_code == 404
