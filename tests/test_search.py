"""
Tests for search endpoint.
"""

import pytest
from unittest.mock import AsyncMock, patch


class TestSearchDocuments:
    """Tests for GET /api/v1/search."""

    def test_search_success(self, client, headers):
        """Test successful search with results."""
        mock_results = {
            "total": 2,
            "took_ms": 15,
            "results": [
                {
                    "id": "doc_1",
                    "title": "Master Service Agreement",
                    "document_type": "contract",
                    "tags": ["corporate"],
                    "score": 8.5,
                    "highlights": {"content": ["...relevant <em>text</em>..."]},
                    "metadata": {"author": "Sarah Chen"},
                    "created_at": "2025-01-01T00:00:00",
                },
                {
                    "id": "doc_2",
                    "title": "Compliance Report",
                    "document_type": "report",
                    "tags": ["compliance"],
                    "score": 6.2,
                    "highlights": None,
                    "metadata": {},
                    "created_at": "2025-02-01T00:00:00",
                },
            ],
            "facets": {
                "document_type": [
                    {"key": "contract", "count": 1},
                    {"key": "report", "count": 1},
                ],
                "tags": [{"key": "corporate", "count": 1}],
            },
        }

        with patch("app.api.search.document_service.search_documents", new_callable=AsyncMock) as mock:
            mock.return_value = mock_results
            response = client.get(
                "/api/v1/search",
                params={"q": "service agreement"},
                headers=headers,
            )

        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 2
        assert len(data["results"]) == 2
        assert data["results"][0]["score"] == 8.5
        assert data["query"] == "service agreement"

    def test_search_empty_results(self, client, headers):
        """Test search with no results."""
        mock_results = {
            "total": 0,
            "took_ms": 3,
            "results": [],
            "facets": {"document_type": [], "tags": []},
        }

        with patch("app.api.search.document_service.search_documents", new_callable=AsyncMock) as mock:
            mock.return_value = mock_results
            response = client.get(
                "/api/v1/search",
                params={"q": "nonexistent query xyz"},
                headers=headers,
            )

        assert response.status_code == 200
        assert response.json()["total"] == 0
        assert response.json()["results"] == []

    def test_search_missing_query(self, client, headers):
        """Test 422 error for missing query parameter."""
        response = client.get("/api/v1/search", headers=headers)
        assert response.status_code == 422

    def test_search_with_type_filter(self, client, headers):
        """Test search with document type filter."""
        mock_results = {
            "total": 1,
            "took_ms": 10,
            "results": [{
                "id": "doc_1",
                "title": "Contract Doc",
                "document_type": "contract",
                "tags": [],
                "score": 5.0,
                "highlights": None,
                "metadata": {},
                "created_at": None,
            }],
            "facets": {"document_type": [], "tags": []},
        }

        with patch("app.api.search.document_service.search_documents", new_callable=AsyncMock) as mock:
            mock.return_value = mock_results
            response = client.get(
                "/api/v1/search",
                params={"q": "agreement", "type": "contract"},
                headers=headers,
            )

        assert response.status_code == 200
        mock.assert_called_once()
        call_kwargs = mock.call_args
        assert call_kwargs.kwargs.get("document_type") == "contract"

    def test_search_no_tenant_header(self, client):
        """Test 400 error for missing tenant header."""
        response = client.get("/api/v1/search", params={"q": "test"})
        assert response.status_code == 400
