"""
Tests for rate limiting middleware.
"""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch


class TestRateLimiting:
    """Tests for rate limiting middleware."""

    def test_rate_limit_headers_present(self, client, headers):
        """Test that rate limit headers are present in response."""
        with patch("app.api.search.document_service.search_documents", new_callable=AsyncMock) as mock:
            mock.return_value = {
                "total": 0, "took_ms": 1, "results": [],
                "facets": {"document_type": [], "tags": []},
            }
            response = client.get(
                "/api/v1/search",
                params={"q": "test"},
                headers=headers,
            )

        assert "X-RateLimit-Limit" in response.headers
        assert "X-RateLimit-Remaining" in response.headers

    def test_rate_limit_exceeded(self, client):
        """Test 429 response when rate limit is exceeded."""
        # Mock Redis pipeline to return count > limit
        mock_pipeline = AsyncMock()
        mock_pipeline.execute = AsyncMock(return_value=[None, None, 999, None])

        mock_client = AsyncMock()
        mock_client.pipeline = MagicMock(return_value=mock_pipeline)

        with patch("app.middleware.tenant_auth.validate_tenant", new_callable=AsyncMock) as mock_tenant, \
             patch("app.middleware.rate_limiter.get_redis_client", return_value=mock_client):
            mock_tenant.return_value = {
                "id": "tenant_acme",
                "name": "Acme",
                "rate_limit_per_minute": 100,
                "max_documents": 5000000,
                "is_active": True,
            }
            response = client.get(
                "/api/v1/search",
                params={"q": "test"},
                headers={"X-Tenant-ID": "tenant_acme"},
            )

        assert response.status_code == 429
        assert "Retry-After" in response.headers
        assert response.json()["error"]["type"] == "RateLimitExceededError"

    def test_health_endpoint_not_rate_limited(self, client):
        """Test that health endpoint is exempt from rate limiting."""
        # Health endpoint should work without tenant header
        with patch("app.services.elasticsearch_service.check_es_health", new_callable=AsyncMock) as es_mock, \
             patch("app.services.tenant_service.check_pg_health", new_callable=AsyncMock) as pg_mock, \
             patch("app.services.cache_service.check_redis_health", new_callable=AsyncMock) as redis_mock:
            es_mock.return_value = {"status": "healthy", "cluster_name": "test", "cluster_status": "green", "number_of_nodes": 1}
            pg_mock.return_value = {"status": "healthy", "version": "15", "pool_size": 5}
            redis_mock.return_value = {"status": "healthy", "version": "7.0"}
            response = client.get("/api/v1/health")

        assert response.status_code == 200
