"""
Application configuration using pydantic-settings.
All settings are loaded from environment variables with sensible defaults.
"""

from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    """Application settings with environment variable support."""

    # ---- App ----
    APP_NAME: str = "DocSearchService"
    APP_VERSION: str = "1.0.0"
    APP_ENV: str = "development"
    DEBUG: bool = True

    # ---- Elasticsearch ----
    ELASTICSEARCH_URL: str = "http://elasticsearch:9200"
    ES_INDEX_PREFIX: str = "docsearch"
    ES_REQUEST_TIMEOUT: int = 30
    ES_MAX_RETRIES: int = 3

    # ---- PostgreSQL ----
    POSTGRES_HOST: str = "postgres"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = "docsearch"
    POSTGRES_USER: str = "docsearch_user"
    POSTGRES_PASSWORD: str = "docsearch_pass_2024"
    DATABASE_URL: str = "postgresql+asyncpg://docsearch_user:docsearch_pass_2024@postgres:5432/docsearch"

    # ---- Redis ----
    REDIS_URL: str = "redis://redis:6379/0"
    CACHE_TTL_SECONDS: int = 60
    CACHE_DOCUMENT_TTL_SECONDS: int = 300

    # ---- S3 (MinIO Local) ----
    S3_ENDPOINT_URL: str = "http://minio:9000"
    S3_ACCESS_KEY: str = "minio_admin"
    S3_SECRET_KEY: str = "minio_password_2024"
    S3_BUCKET_NAME: str = "docsearch-documents"
    S3_REGION_NAME: str = "us-east-1"
    S3_LOCAL_STORAGE_DIR: str = "data/local_storage"
    S3_SIMULATED_DIR: str = "data/s3_storage"

    # ---- Celery ----
    CELERY_BROKER_URL: str = "redis://redis:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://redis:6379/2"

    # ---- Rate Limiting ----
    RATE_LIMIT_PER_MINUTE: int = 100
    RATE_LIMIT_BURST: int = 20

    # ---- Search ----
    SEARCH_DEFAULT_PAGE_SIZE: int = 10
    SEARCH_MAX_PAGE_SIZE: int = 100

    @property
    def es_index_name(self) -> str:
        """Base index name prefix."""
        return self.ES_INDEX_PREFIX

    def get_tenant_index(self, tenant_id: str) -> str:
        """Get the Elasticsearch index name for a specific tenant."""
        return f"{self.ES_INDEX_PREFIX}_{tenant_id}"

    class Config:
        env_file = ".env"
        case_sensitive = True


@lru_cache()
def get_settings() -> Settings:
    """Cached settings instance — loaded once per process."""
    return Settings()
