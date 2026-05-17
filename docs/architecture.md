# Architecture Design Document

## Distributed Document Search Service — Legal Document Platform

**Author:** Tushar Subhra Roy  
**Date:** May 2026  
**Version:** 1.0

---

## 1. Overview

This document describes the architecture of a distributed document search service designed for enterprise legal document management. The system handles 10M+ documents across multiple law firm tenants with sub-second full-text search, tenant isolation, and horizontal scalability.

**Use Case:** A multi-tenant legal document search platform where law firms (tenants) can index, search, and manage contracts, briefs, compliance reports, and other legal documents with millisecond-level search latency.

---

## 2. High-Level System Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                         Client Layer                                │
│    curl / Postman / Web UI / Internal Services                      │
└──────────────────────────────┬──────────────────────────────────────┘
                               │ HTTPS / REST
                               ▼
┌─────────────────────────────────────────────────────────────────────┐
│                      API Gateway (FastAPI)                          │
│  ┌──────────────┐  ┌───────────────┐  ┌──────────────────┐        │
│  │ Tenant Auth   │→│ Rate Limiter   │→│  Request Router   │        │
│  │ (X-Tenant-ID) │  │ (Redis ZSET)  │  │  (FastAPI)       │        │
│  └──────────────┘  └───────────────┘  └──────────────────┘        │
│                                                                     │
│  Endpoints:                                                         │
│  POST /api/v1/documents        GET /api/v1/search                  │
│  GET  /api/v1/documents/{id}   GET /api/v1/health                  │
│  DELETE /api/v1/documents/{id} POST /api/v1/documents/bulk         │
└───────────┬──────────────┬──────────────┬──────────────────────────┘
            │              │              │
    ┌───────▼──────┐ ┌────▼────────┐ ┌──▼────────────────┐
    │ PostgreSQL 15│ │ Redis 7     │ │ Elasticsearch 8    │
    │              │ │             │ │                    │
    │ • Documents  │ │ • Query     │ │ • Per-tenant       │
    │   metadata   │ │   cache     │ │   indices          │
    │ • Tenant     │ │ • Document  │ │ • Full-text search │
    │   config     │ │   cache     │ │ • BM25 ranking     │
    │ • Source of  │ │ • Rate      │ │ • Fuzzy matching   │
    │   truth      │ │   limits    │ │ • Highlighting     │
    │              │ │ • Task      │ │ • Faceted search   │
    │              │ │   broker    │ │ • Aggregations     │
    └──────────────┘ └─────────────┘ └────────────────────┘
                            │
                     ┌──────▼──────┐
                     │ Celery      │
                     │ Worker      │
                     │             │
                     │ • Async     │
                     │   indexing  │
                     │ • Bulk ops  │
                     │ • Retries   │
                     └─────────────┘
```

---

## 3. Data Flow Diagrams

### 3.1 Document Indexing Flow

```
Client                API Gateway         PostgreSQL       Elasticsearch      Redis
  │                       │                   │                  │              │
  │  POST /documents      │                   │                  │              │
  │──────────────────────>│                   │                  │              │
  │                       │                   │                  │              │
  │                       │  Validate tenant  │                  │              │
  │                       │──────────────────>│                  │              │
  │                       │  Tenant config    │                  │              │
  │                       │<──────────────────│                  │              │
  │                       │                   │                  │              │
  │                       │  Check rate limit │                  │              │
  │                       │─────────────────────────────────────────────────-->│
  │                       │  Rate limit OK    │                  │              │
  │                       │<───────────────────────────────────────────────────│
  │                       │                   │                  │              │
  │                       │  INSERT document  │                  │              │
  │                       │──────────────────>│                  │              │
  │                       │  Document record  │                  │              │
  │                       │<──────────────────│                  │              │
  │                       │                   │                  │              │
  │                       │  Index document   │                  │              │
  │                       │─────────────────────────────────────>│              │
  │                       │  Indexed OK       │                  │              │
  │                       │<─────────────────────────────────────│              │
  │                       │                   │                  │              │
  │                       │  Invalidate cache │                  │              │
  │                       │─────────────────────────────────────────────────-->│
  │                       │                   │                  │              │
  │  202 Accepted         │                   │                  │              │
  │<──────────────────────│                   │                  │              │
```

### 3.2 Search Flow

```
Client                API Gateway         Redis            Elasticsearch
  │                       │                  │                  │
  │  GET /search?q=...    │                  │                  │
  │──────────────────────>│                  │                  │
  │                       │                  │                  │
  │                       │  Check cache     │                  │
  │                       │─────────────────>│                  │
  │                       │                  │                  │
  │          ┌────────────┴──────────────────┤                  │
  │          │  CACHE HIT                    │                  │
  │          │  Return cached results        │                  │
  │<─────────┤                               │                  │
  │          │                               │                  │
  │          │  CACHE MISS                   │                  │
  │          │  Execute ES query             │                  │
  │          │───────────────────────────────────────────────-->│
  │          │  Search results + facets      │                  │
  │          │<────────────────────────────────────────────────│
  │          │                               │                  │
  │          │  Store in cache (TTL: 60s)    │                  │
  │          │──────────────────────────────>│                  │
  │          │                               │                  │
  │  200 OK  │                               │                  │
  │<─────────┤                               │                  │
```

---

## 4. Database & Storage Strategy

### 4.1 PostgreSQL 15 — Source of Truth

**Role:** Authoritative store for document metadata, tenant configuration, and system state.

**Why PostgreSQL:**
- ACID guarantees for data integrity (critical for legal documents)
- Rich indexing (B-tree, GIN for JSONB, GIN for arrays)
- Row-level security potential for multi-tenancy
- Mature ecosystem for migrations, backups, replication

**Schema Design:**
- `tenants` — Tenant configuration (rate limits, quotas, status)
- `documents` — Document metadata with soft-delete support
- Indexes on `tenant_id`, `status`, `document_type`, `tags` (GIN), `metadata` (GIN)

### 4.2 Elasticsearch 8 — Search Engine

**Role:** Full-text search with relevance ranking, fuzzy matching, and faceted search.

**Why Elasticsearch:**
- Purpose-built inverted index for sub-second full-text search
- BM25 relevance scoring out of the box
- Native support for fuzzy matching, highlighting, aggregations
- Horizontal sharding for scaling beyond single-node
- Custom analyzers for domain-specific tokenization

**Index Design:**
- One index per tenant (`docsearch_tenant_acme`, `docsearch_tenant_globex`, etc.)
- Custom analyzers: `content_analyzer` (snowball stemming) + `title_analyzer` (standard)
- Field boosting: title (3x), tags (2x), content (1x)

### 4.3 Redis 7 — Cache + Rate Limiting + Message Broker

**Role:** Multi-purpose in-memory store for caching, rate limiting, and Celery task brokering.

**Why Redis:**
- Sub-millisecond latency for cache operations
- Native sorted sets for sliding window rate limiting
- Reliable message broker for Celery
- LRU eviction policy for automatic memory management

---

## 5. API Design

### 5.1 Endpoints

| Method | Path | Description | Auth Required |
|--------|------|-------------|:---:|
| `POST` | `/api/v1/documents` | Create & index a document | ✓ |
| `GET` | `/api/v1/documents/{id}` | Get document by ID | ✓ |
| `DELETE` | `/api/v1/documents/{id}` | Soft-delete a document | ✓ |
| `POST` | `/api/v1/documents/bulk` | Bulk index (up to 1000) | ✓ |
| `GET` | `/api/v1/search` | Full-text search | ✓ |
| `GET` | `/api/v1/health` | Dependency health check | ✗ |

### 5.2 Search Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `q` | string | required | Search query |
| `type` | string | null | Filter by document_type |
| `tags` | string | null | Comma-separated tag filter |
| `from` | int | 0 | Pagination offset |
| `size` | int | 10 | Results per page (max 100) |
| `sort_by` | string | relevance | Sort: relevance, created_at, title |
| `fuzziness` | string | AUTO | Fuzzy level: AUTO, 0, 1, 2 |
| `highlight` | bool | true | Enable highlighting |

### 5.3 Authentication

Multi-tenancy is enforced via the `X-Tenant-ID` HTTP header. All non-health endpoints require this header. The middleware validates the tenant against PostgreSQL before processing any request.

---

## 6. Consistency Model & Trade-offs

| Operation | Consistency | Explanation |
|-----------|-------------|-------------|
| Document write (PG) | **Strong** | PostgreSQL provides ACID guarantees |
| Search index (ES) | **Eventual** | ~1s delay via `refresh_interval: 1s` |
| Cache | **Eventual** | TTL-based expiry (60s for searches, 300s for documents) |
| Rate limiting | **Best-effort** | Redis sorted sets; fail-open if Redis is down |

**Key Trade-off:** We prioritize search performance over perfect consistency. A newly created document may not appear in search results for ~1 second. For a legal document platform, this is acceptable because:
1. Documents are typically reviewed hours/days after upload
2. The PG-based `GET /documents/{id}` endpoint provides immediate read-after-write consistency
3. The 1-second ES refresh is configurable per-tenant if needed

---

## 7. Caching Strategy

### Three-Layer Cache Architecture

| Layer | Key Pattern | TTL | Invalidation |
|-------|-----------|-----|-------------|
| Query Cache | `search:{md5(tenant+params)}` | 60s | On document create/delete |
| Document Cache | `doc:{tenant_id}:{doc_id}` | 300s | On document update/delete |
| Tenant Config | In-process (PG query cache) | Per-request | Middleware validates each request |

**Design Principles:**
- **Fail-open:** Cache failures don't break the service — requests bypass cache gracefully
- **Tenant-scoped:** Cache keys are namespaced by tenant to prevent data leakage
- **Conservative TTLs:** Short TTLs (60s for search) trade cache hit rate for freshness

---

## 8. Message Queue Usage

**Technology:** Redis-backed Celery for asynchronous operations.

**Current Usage:**
- Background document indexing for bulk operations
- Retry logic with exponential backoff (max 3 retries)

**Production Usage (planned):**
- Async document indexing for all writes (currently synchronous for prototype simplicity)
- Index rebuild/reindex tasks
- Scheduled cleanup of soft-deleted documents
- Cross-tenant reporting and analytics

---

## 9. Multi-Tenancy Approach

### Data Isolation Strategy

```
                    ┌─────────────────────────────────────┐
                    │           API Layer                  │
                    │  X-Tenant-ID header validation       │
                    │  Per-tenant rate limiting             │
                    └───────┬───────────┬─────────────────┘
                            │           │
                 ┌──────────▼──┐  ┌─────▼──────────────┐
                 │ PostgreSQL  │  │  Elasticsearch      │
                 │             │  │                     │
                 │ Shared DB   │  │  Separate Indices   │
                 │ tenant_id   │  │  docsearch_tenant_a │
                 │ column      │  │  docsearch_tenant_b │
                 │ (row-level) │  │  docsearch_tenant_c │
                 └─────────────┘  └─────────────────────┘
```

| Concern | Approach |
|---------|----------|
| **Authentication** | `X-Tenant-ID` header (prototype); JWT in production |
| **ES Data Isolation** | Separate index per tenant (strongest isolation) |
| **PG Data Isolation** | Shared schema with `tenant_id` column filter |
| **Rate Limiting** | Per-tenant sliding window in Redis |
| **Cache Isolation** | Tenant-scoped cache keys |
| **Quota Enforcement** | Per-tenant document limits |

**Why separate ES indices per tenant:**
1. **Performance isolation** — one tenant's heavy queries don't slow others
2. **Security** — no risk of cross-tenant data leakage in search results
3. **Flexibility** — different index settings per tenant (analyzers, shard count)
4. **Operations** — independent reindexing, backup, and deletion per tenant

---

## 10. Technology Summary

| Component | Technology | Purpose | Port |
|-----------|-----------|---------|------|
| API Server | FastAPI (Python 3.11) | REST API, middleware, routing | 8000 |
| Search Engine | Elasticsearch 8.14 | Full-text search, ranking | 9200 |
| Metadata Store | PostgreSQL 15 | Document/tenant data, source of truth | 5432 |
| Cache/Broker | Redis 7 | Caching, rate limiting, task queue | 6379 |
| Task Worker | Celery 5.4 | Async document indexing | — |
| Orchestration | Docker Compose | Local multi-service deployment | — |

---

## 11. Architectural Assumptions & Clarifications (Design Q&A)

This section provides explicit answers and architectural considerations for the design questions raised during planning:

### Document Characteristics

#### 1. What is the expected maximum size of a single document?
*   **Design Choice:** The prototype assumes an average document size of **1 MB** (typical for legal filings, contracts, and policies) and is designed to enforce a maximum limit of **10 MB** at the API gateway level.
*   **Rationale:** Preventing excessively large payloads protects the API server heap from exhaustion and limits downstream resource consumption during full-text tokenization/indexing in Elasticsearch.

#### 2. Are documents purely text-based, or should the design account for mixed content?
*   **Design Choice:** In this architecture, documents are ingested as text via the JSON payload. For mixed content (PDFs, DOCX, attachments, images), a production pipeline utilizes an asynchronous extraction microservice (e.g., using Apache Tika or AWS Textract OCR).
*   **Storage Strategy:** The binary file itself is written directly to an object store (e.g., AWS S3), and only the extracted, clean text is passed to this service's `/api/v1/documents` endpoint for database metadata indexing and Elasticsearch tokenization.

#### 3. What languages/character sets should be supported?
*   **Design Choice:** The system supports multilingual document sets out-of-the-box by using full UTF-8 character encoding throughout the stack (FastAPI, PostgreSQL, Redis, and Elasticsearch).
*   **Relevance:** In the current prototype, the indices use standard analyzers. For production, the per-tenant Elasticsearch index settings can be configured dynamically to use language-specific stemmers (e.g., `english`, `french`, `spanish`, or custom CJK analyzers) mapped to the tenant's primary operational language.

---

### Search & Indexing

#### 4. What types of search are prioritized — keyword/full-text, semantic, or both?
*   **Design Choice:** The service prioritizes **highly performant keyword-based and full-text search with relevance ranking** utilizing Elasticsearch's standard BM25 algorithm, supplemented with typo tolerance/fuzzy matching, highlighting, and search facets.
*   **Forward Compatibility:** The architecture is designed to be fully forward-compatible with semantic vector search. Since Elasticsearch 8 is used, we can easily add a `dense_vector` field type to our indices, ingest document embeddings, and leverage kNN (k-Nearest Neighbors) search combined with BM25 using Reciprocal Rank Fusion (RRF) for hybrid search capabilities.

#### 5. Should search results support filters or facets?
*   **Design Choice:** Yes, faceted search and filtering are natively supported and fully implemented in the search query structure (`app/services/elasticsearch_service.py`).
*   **Details:** The API dynamically aggregates search results by `document_type` and `tags` using Elasticsearch aggregations. Clients can filter search results dynamically using request parameters (e.g., `type` and `tags`), ensuring sub-second response times even when aggregations are calculated concurrently.

#### 6. Is real-time indexing required, or is a small delay acceptable?
*   **Design Choice:** Near-Real-Time (NRT) searchability is assumed, with an acceptable indexing delay of up to **1 second**.
*   **Performance Trade-off:** By running Elasticsearch with a standard 1-second `refresh_interval`, we avoid making expensive synchronous commit operations on every individual document post request. For transactional metadata read-after-write consistency, the database-backed `GET /api/v1/documents/{id}` is strictly synchronous and strongly consistent.

---

### Multi-Tenancy & Scale

#### 7. Is the 10M document count shared across all tenants, or per tenant?
*   **Design Choice:** The system is architected to handle **10M+ documents per tenant** or **100M+ documents collectively** across thousands of tenants.
*   **Isolation Scale:** By isolating each tenant into their own Elasticsearch index, we ensure that index sizes remain compact, shards can be balanced across the cluster, and massive tenants do not degrade performance for smaller ones.

#### 8. Are there any specific compliance requirements (e.g., GDPR, data residency)?
*   **Design Choice:** Yes. The "Silo Indexing" approach (separate index per tenant in Elasticsearch) and tenant partition strategy inside the PostgreSQL relational database directly address strict regulatory compliance:
    *   **GDPR Right to Be Forgotten:** Complete deletion of a tenant's entire search index is a single atomic `DELETE` command on the index, ensuring no orphaned residual data remains.
    *   **Data Residency:** Elasticsearch index routing can be bound to specific hardware nodes. This allows a tenant's index to be locked to European servers (e.g., in `eu-west-1`) or US servers (e.g., in `us-east-1`) to meet local data governance laws without requiring separate platform deployments.

