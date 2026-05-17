"""
Tests for health check endpoint.
"""

import pytest
from unittest.mock import AsyncMock, patch


class TestHealthCheck:
    """Tests for GET /api/v1/health."""

    def test_health_all_healthy(self, client):
        """Test health check when all dependencies are healthy."""
        with patch("app.api.health.check_es_health", new_callable=AsyncMock) as es_mock, \
             patch("app.api.health.check_pg_health", new_callable=AsyncMock) as pg_mock, \
             patch("app.api.health.check_redis_health", new_callable=AsyncMock) as redis_mock:
            es_mock.return_value = {"status": "healthy", "cluster_name": "test", "cluster_status": "green", "number_of_nodes": 1}
            pg_mock.return_value = {"status": "healthy", "version": "PostgreSQL 15", "pool_size": 5}
            redis_mock.return_value = {"status": "healthy", "version": "7.0.0"}

            response = client.get("/api/v1/health")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["dependencies"]["elasticsearch"]["status"] == "healthy"
        assert data["dependencies"]["postgresql"]["status"] == "healthy"
        assert data["dependencies"]["redis"]["status"] == "healthy"

    def test_health_degraded(self, client):
        """Test health check when a dependency is unhealthy."""
        with patch("app.api.health.check_es_health", new_callable=AsyncMock) as es_mock, \
             patch("app.api.health.check_pg_health", new_callable=AsyncMock) as pg_mock, \
             patch("app.api.health.check_redis_health", new_callable=AsyncMock) as redis_mock:
            es_mock.return_value = {"status": "unhealthy", "error": "Connection refused"}
            pg_mock.return_value = {"status": "healthy", "version": "PostgreSQL 15", "pool_size": 5}
            redis_mock.return_value = {"status": "healthy", "version": "7.0.0"}

            response = client.get("/api/v1/health")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "degraded"
        assert data["dependencies"]["elasticsearch"]["status"] == "unhealthy"

    def test_health_no_tenant_header_required(self, client):
        """Test that health endpoint doesn't require tenant header."""
        with patch("app.api.health.check_es_health", new_callable=AsyncMock) as es_mock, \
             patch("app.api.health.check_pg_health", new_callable=AsyncMock) as pg_mock, \
             patch("app.api.health.check_redis_health", new_callable=AsyncMock) as redis_mock:
            es_mock.return_value = {"status": "healthy", "cluster_name": "test", "cluster_status": "green", "number_of_nodes": 1}
            pg_mock.return_value = {"status": "healthy", "version": "PostgreSQL 15", "pool_size": 5}
            redis_mock.return_value = {"status": "healthy", "version": "7.0.0"}

            # No X-Tenant-ID header — should still work
            response = client.get("/api/v1/health")

        assert response.status_code == 200
