# Distributed Document Search Service

A production-grade distributed document search service demonstrating enterprise architectural patterns including multi-tenancy, full-text search with relevance ranking, caching, rate limiting, and horizontal scalability.

**Use Case:** Multi-tenant legal document search platform for law firms to index, search, and manage contracts, briefs, compliance reports, and other legal documents.

---

## 🏗️ Architecture

```
┌────────────────────────────────────────────────────────────────┐
│                     Client (curl / Postman)                    │
└───────────────────────────┬────────────────────────────────────┘
                            │ REST API
                            ▼
┌────────────────────────────────────────────────────────────────┐
│                    FastAPI Gateway (:8000)                      │
│         Tenant Auth → Rate Limiting → Request Routing          │
└──────┬──────────────────┬──────────────────┬───────────────────┘
       │                  │                  │
  ┌────▼─────┐     ┌──────▼──────┐    ┌──────▼──────────┐
  │PostgreSQL│     │   Redis 7    │    │ Elasticsearch 8 │
  │  15      │     │              │    │                 │
  │ Metadata │     │ Cache, Rate  │    │ Full-text       │
  │ Source of│     │ Limits, Msg  │    │ Search, BM25,   │
  │ Truth    │     │ Broker       │    │ Fuzzy, Facets   │
  └──────────┘     └──────┬───────┘    └─────────────────┘
                          │
                   ┌──────▼───────┐
                   │ Celery Worker │
                   │ Async Index  │
                   └──────────────┘
```

### Key Features

| Feature | Implementation |
|---------|---------------|
| **Full-Text Search** | Elasticsearch 8 with BM25 relevance ranking |
| **Fuzzy Matching** | Typo tolerance via `fuzziness: AUTO` |
| **Faceted Search** | Document type and tag aggregations |
| **Highlighting** | Search term highlighting in results |
| **Multi-Tenancy** | Separate ES index per tenant, header-based auth |
| **Rate Limiting** | Per-tenant sliding window using Redis sorted sets |
| **Caching** | 3-layer Redis cache (query, document, config) |
| **Async Processing** | Celery workers for background indexing |
| **Health Checks** | Dependency-aware health endpoint |

---

## 🚀 Quick Start

### Prerequisites

- **Docker** (v20+) and **Docker Compose** (v2+)
- **8GB+ RAM** available for Docker (Elasticsearch needs ~2GB)
- **curl** or **Postman** for API testing

### 1. Clone & Setup

```bash
git clone <repository-url>
cd TestRunner

# Copy environment config
cp .env.example .env
```

### 2. Start All Services

```bash
docker-compose up --build -d
```

This starts 5 services:
- **API** → `http://localhost:8000`
- **Elasticsearch** → `http://localhost:9200`
- **PostgreSQL** → `localhost:5432`
- **Redis** → `localhost:6379`
- **Celery Worker** → background process

Wait ~30 seconds for Elasticsearch to initialize, then verify:

```bash
# Check health (all dependencies should be "healthy")
curl http://localhost:8000/api/v1/health | python3 -m json.tool
```

### 3. Seed Sample Data (100K+ Documents)

```bash
# Seed 100,000 documents across 3 tenants (~2-3 minutes)
docker-compose exec api python scripts/seed_data.py

# Or seed a smaller dataset for quick testing
docker-compose exec api python scripts/seed_data.py 10000
```

### 4. Try the API

```bash
# Run the sample requests script (tests all endpoints)
chmod +x scripts/sample_requests.sh
./scripts/sample_requests.sh
```

Or try individual requests:

```bash
# Search for documents
curl -s "http://localhost:8000/api/v1/search?q=compliance+review&size=5" \
  -H "X-Tenant-ID: tenant_acme" | python3 -m json.tool

# Create a document
curl -s -X POST "http://localhost:8000/api/v1/documents" \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: tenant_acme" \
  -d '{
    "title": "Non-Disclosure Agreement - Project Alpha",
    "content": "This Non-Disclosure Agreement is entered into between...",
    "document_type": "contract",
    "tags": ["nda", "confidential", "corporate"],
    "metadata": {"author": "Sarah Chen", "department": "Corporate Law"}
  }' | python3 -m json.tool

# Fuzzy search (handles typos!)
curl -s "http://localhost:8000/api/v1/search?q=complianse&fuzziness=AUTO" \
  -H "X-Tenant-ID: tenant_acme" | python3 -m json.tool
```

### 5. Run Benchmarks

```bash
# Run performance benchmark (after seeding data)
docker-compose exec api python scripts/benchmark.py --host http://localhost:8000
```

### 6. Interactive API Docs

Open **Swagger UI**: [http://localhost:8000/docs](http://localhost:8000/docs)

---

## 📡 API Reference

All endpoints except `/api/v1/health` require the `X-Tenant-ID` header.

### Available Tenants (Pre-seeded)

| Tenant ID | Name | Rate Limit |
|-----------|------|:----------:|
| `tenant_acme` | Acme Legal Corp | 200/min |
| `tenant_globex` | Globex Industries | 150/min |
| `tenant_initech` | Initech Solutions | 100/min |

### Endpoints

#### `POST /api/v1/documents` — Create a Document

```bash
curl -X POST "http://localhost:8000/api/v1/documents" \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: tenant_acme" \
  -d '{
    "title": "Master Service Agreement",
    "content": "Full document content here...",
    "document_type": "contract",
    "tags": ["corporate", "services"],
    "metadata": {"author": "Jane Smith"}
  }'
```

**Response (202):**
```json
{
  "id": "doc_a1b2c3d4e5f6g7h8",
  "status": "indexed",
  "message": "Document created and indexed successfully"
}
```

#### `GET /api/v1/search` — Search Documents

```bash
# Basic search
curl "http://localhost:8000/api/v1/search?q=merger+agreement" \
  -H "X-Tenant-ID: tenant_acme"

# With filters
curl "http://localhost:8000/api/v1/search?q=compliance&type=report&size=20&sort_by=created_at" \
  -H "X-Tenant-ID: tenant_acme"

# Fuzzy search
curl "http://localhost:8000/api/v1/search?q=confidentail&fuzziness=2" \
  -H "X-Tenant-ID: tenant_acme"
```

**Search Parameters:**

| Param | Type | Default | Description |
|-------|------|---------|-------------|
| `q` | string | required | Search query |
| `type` | string | — | Filter by document type |
| `tags` | string | — | Comma-separated tag filter |
| `from` | int | 0 | Pagination offset |
| `size` | int | 10 | Results per page (max 100) |
| `sort_by` | string | relevance | `relevance`, `created_at`, `title` |
| `fuzziness` | string | AUTO | `AUTO`, `0`, `1`, `2` |
| `highlight` | bool | true | Enable search highlighting |

#### `GET /api/v1/documents/{id}` — Get Document

```bash
curl "http://localhost:8000/api/v1/documents/doc_abc123" \
  -H "X-Tenant-ID: tenant_acme"
```

#### `DELETE /api/v1/documents/{id}` — Delete Document

```bash
curl -X DELETE "http://localhost:8000/api/v1/documents/doc_abc123" \
  -H "X-Tenant-ID: tenant_acme"
```

#### `GET /api/v1/health` — Health Check

```bash
curl "http://localhost:8000/api/v1/health"
```

**Response:**
```json
{
  "status": "healthy",
  "service": "DocSearchService",
  "version": "1.0.0",
  "dependencies": {
    "elasticsearch": {"status": "healthy", "cluster_status": "green"},
    "postgresql": {"status": "healthy", "version": "PostgreSQL 15"},
    "redis": {"status": "healthy", "version": "7.0.0"}
  }
}
```

---

## 🧪 Running Tests

```bash
# Run all tests
docker-compose exec api pytest tests/ -v

# Run specific test file
docker-compose exec api pytest tests/test_search.py -v

# Run with coverage
docker-compose exec api pytest tests/ -v --cov=app --cov-report=term-missing
```

---

## 📂 Project Structure

```
TestRunner/
├── docker-compose.yml              # 5-service orchestration
├── Dockerfile                       # Multi-stage build
├── requirements.txt                 # Python dependencies
├── .env.example                     # Environment template
├── app/
│   ├── main.py                      # FastAPI entry point
│   ├── config.py                    # Pydantic settings
│   ├── models/                      # Request/response models
│   │   ├── document.py              # Document schemas
│   │   └── search.py                # Search schemas
│   ├── api/                         # REST endpoints
│   │   ├── documents.py             # CRUD operations
│   │   ├── search.py                # Search endpoint
│   │   └── health.py                # Health check
│   ├── services/                    # Business logic
│   │   ├── elasticsearch_service.py # ES operations
│   │   ├── cache_service.py         # Redis caching
│   │   ├── tenant_service.py        # Tenant + PG ops
│   │   └── document_service.py      # Orchestration
│   ├── middleware/                   # Request middleware
│   │   ├── tenant_auth.py           # Tenant validation
│   │   └── rate_limiter.py          # Per-tenant limits
│   └── workers/                     # Async tasks
│       ├── celery_app.py            # Celery config
│       └── indexing_tasks.py        # Index tasks
├── scripts/
│   ├── init_db.sql                  # PostgreSQL schema
│   ├── seed_data.py                 # Data generator
│   ├── benchmark.py                 # Performance testing
│   └── sample_requests.sh           # API examples
├── tests/                           # Test suite
│   ├── conftest.py                  # Fixtures
│   ├── test_documents.py            # Document tests
│   ├── test_search.py               # Search tests
│   ├── test_rate_limiting.py        # Rate limit tests
│   └── test_health.py               # Health tests
└── docs/
    ├── architecture.md              # Architecture design
    ├── production_readiness.md      # Production analysis
    └── experience_showcase.md       # Experience examples
```

---

## 🛑 Stopping & Cleanup

```bash
# Stop all services
docker-compose down

# Stop and remove all data (volumes)
docker-compose down -v

# View logs
docker-compose logs -f api
docker-compose logs -f elasticsearch
```

---

## 📄 Documentation

| Document | Description |
|----------|-------------|
| [Architecture Design](docs/architecture.md) | System architecture, data flow, API design |
| [Production Readiness](docs/production_readiness.md) | Scalability, security, resilience analysis |
| [Experience Showcase](docs/experience_showcase.md) | Enterprise experience examples |

---

## 🛠️ Tech Stack

| Component | Technology | Version |
|-----------|-----------|:-------:|
| API Framework | FastAPI + Uvicorn | 0.111 |
| Search Engine | Elasticsearch | 8.14 |
| Database | PostgreSQL | 15 |
| Cache/Broker | Redis | 7 |
| Task Queue | Celery | 5.4 |
| Language | Python | 3.11 |
| Orchestration | Docker Compose | 3.9 |
