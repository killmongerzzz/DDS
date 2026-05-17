# Architecture Design Document

## Distributed Document Search Service — Legal Document Platform

**Author:** Tushar Subhra Roy  
**Date:** May 2025  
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
