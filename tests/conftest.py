"""
Pytest configuration and fixtures.
"""

import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient


@pytest.fixture(scope="session")
def event_loop():
    """Create an event loop for the test session."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def mock_tenant_validate():
    """Mock tenant validation to return a valid tenant."""
    with patch("app.middleware.tenant_auth.validate_tenant") as mock:
        mock.return_value = {
            "id": "tenant_acme",
            "name": "Acme Legal Corp",
            "rate_limit_per_minute": 200,
            "max_documents": 5000000,
            "is_active": True,
        }
        yield mock


@pytest.fixture
def mock_redis():
    """Mock Redis client for rate limiting and caching."""
    mock_pipeline = AsyncMock()
    mock_pipeline.execute = AsyncMock(return_value=[None, None, 1, None])

    mock_client = AsyncMock()
    mock_client.get = AsyncMock(return_value=None)
    mock_client.set = AsyncMock(return_value=True)
    mock_client.delete = AsyncMock(return_value=1)
    mock_client.pipeline = MagicMock(return_value=mock_pipeline)
    mock_client.info = AsyncMock(return_value={"redis_version": "7.0.0"})

    with patch("app.services.cache_service.get_redis_client", return_value=mock_client), \
         patch("app.middleware.rate_limiter.get_redis_client", return_value=mock_client):
        yield mock_client


@pytest.fixture
def mock_pg_pool():
    """Mock PostgreSQL pool."""
    mock_conn = AsyncMock()
    mock_pool = AsyncMock()
    mock_pool.acquire = MagicMock(return_value=AsyncMock(
        __aenter__=AsyncMock(return_value=mock_conn),
        __aexit__=AsyncMock(return_value=False),
    ))
    mock_pool.get_size = MagicMock(return_value=5)

    with patch("app.services.tenant_service.get_pg_pool", return_value=mock_pool):
        yield mock_pool, mock_conn


@pytest.fixture
def mock_es():
    """Mock Elasticsearch client."""
    mock_client = AsyncMock()
    mock_client.indices.exists = AsyncMock(return_value=True)
    mock_client.indices.create = AsyncMock()
    mock_client.index = AsyncMock()
    mock_client.delete = AsyncMock()
    mock_client.cluster.health = AsyncMock(return_value={
        "status": "green",
        "cluster_name": "test",
        "number_of_nodes": 1,
    })

    with patch("app.services.elasticsearch_service.get_es_client", return_value=mock_client):
        yield mock_client


@pytest.fixture
def client(mock_tenant_validate, mock_redis, mock_pg_pool, mock_es):
    """Create a test client with all dependencies mocked."""
    from app.main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture
def headers():
    """Default request headers with tenant ID."""
    return {"X-Tenant-ID": "tenant_acme"}
