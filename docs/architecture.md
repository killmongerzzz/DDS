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

## 8. Staged Local Document Ingestion Pipeline & Redis Queue Architecture

**Technology:** Redis-backed Celery serving as a local production-grade Redis Queue (RQ) system.

### 8.1 Architectural Decisions & Core Constraints

The ingestion and indexing system has been designed under strict limits to ensure absolute resilience, high throughput, and zero resource starvation on a single local repository deployment:

#### Constraint 1: Maximum Allowed Ingest File Size (100 MB)
*   **Architectural Limit:** Enforced at the FastAPI Gateway and streaming parser.
*   **Rationale:** Allowing unrestricted files (e.g. > 100 MB) locally risks rapid disk space exhaustion and high RAM spike buffers during file staging. 100 MB is the optimal threshold—it fully supports extremely long legal filings, compliance audit briefs, and large multi-part PDFs (typically < 30 MB), while safeguarding system health.

#### Constraint 2: Elasticsearch Row/Document Content Limit (10 MB)
*   **Architectural Limit:** Text contents indexed in Elasticsearch are capped at **10 MB** (approximately 10,000,000 characters).
*   **Rationale:** Storing massive blocks of text directly in Elasticsearch degrades indexing throughput, increases JVM heap pressure during search queries, and balloons segment sizes. It also dampens the effectiveness of TF-IDF / BM25 relevance scoring because extremely long documents dilute search term frequency ratios. 
*   **Decoupled Archiving Strategy:** The original binary/text file remains fully preserved in the durable local repository vault (`data/s3_storage`). Only the searchable text segment (capped at 10 MB) is indexed in Elasticsearch, creating a highly efficient separation between *Search Indexing* and *Bulk Content Archival*.

---

### 8.2 End-to-End Local Pipeline Workflow

The ingestion pipeline completely decouples document uploading from content extraction and indexing, avoiding slow synchronous REST API thread-blocking.

```
==================================================================================
                 LOCAL DOCUMENT STAGING & INGESTION PIPELINE FLOW
==================================================================================

 [ Client / User ]
        │
        │  (1) Upload File (POST /api/v1/documents/upload)
        ▼
 [ FastAPI Gateway API ]
        │
        ├── (2) Stream file to local staging: data/local_storage/{tenant}/{doc_id}_{name}
        ├── (3) Record pending state in PostgreSQL DB: status = 'pending_ingestion'
        ├── (4) Queue async background job via local Redis Queue (Celery broker)
        ▼
 [ FastAPI Gateway API ] ── (5) Returns HTTP 202 Accepted to Client (Instantly!)

 ───────────────────────────── ( Asynchronous Processing ) ─────────────────────────────

 [ Local Redis Queue ]
        │
        │  (6) Worker picks up queued ingestion task
        ▼
 [ Celery Ingestion Worker ]
        │
        ├── (7) Extract text from Staging File (decodes UTF-8 / safe binary metadata)
        ├── (8) Cap searchable content to 10 MB limit (JVM heap protection)
        ├── (9) Copy staging file to permanent vault: data/s3_storage/{tenant}/{doc_id}_{name}
        ├── (10) Delete temporary staging file (automatic disk space cleanup)
        ├── (11) Commit text & vault JSON metadata to Postgres (status = 'active')
        ├── (12) Index searchable 10 MB text and vault path in Elasticsearch 8
        ├── (13) Mark document as ES-indexed in Postgres (es_indexed = true)
        └── (14) Evict search cache in Redis (ensures immediate search query freshness)
==================================================================================
```


---

### 8.3 Ingestion Schema & Sample Data Formats

#### A. PostgreSQL Relational Schema Sample (Source of Truth)

##### State 1: Staged (`status = 'pending_ingestion'`)
When a document is first uploaded, it is written to disk and a row is immediately committed to PostgreSQL to maintain transaction consistency. The `content` column contains a pending placeholder to satisfy `NOT NULL` requirements.

```sql
SELECT id, tenant_id, title, content, document_type, tags, metadata, status, es_indexed, created_at, updated_at 
FROM documents 
WHERE id = 'doc_c79bf773669146debf28c688bb6b3e64';
```

**Database Row Output:**
```
-[ RECORD 1 ]-+--------------------------------------------------------------------------------------
id            | doc_c79bf773669146debf28c688bb6b3e64
tenant_id     | tenant_acme
title         | TechCorp Master Service Agreement 2026
content       | [Pending Ingestion & Extraction]
document_type | contract
tags          | {staged,msa,queue}
metadata      | {"staged_by": "admin", "original_filename": "techcorp_msa_2026.txt"}
status        | pending_ingestion
es_indexed    | f
created_at    | 2026-05-18 00:23:53.12543+05:30
updated_at    | 2026-05-18 00:23:53.12543+05:30
```

##### State 2: Ingested & Active (`status = 'active'`)
Once the background Celery worker extracts the text and stores the file permanently, it updates the row, promoting it to `'active'` and writing rich vault parameters into the `metadata` JSONB column.

```sql
SELECT id, tenant_id, title, SUBSTRING(content, 1, 80) AS snippet, metadata, status, es_indexed, updated_at 
FROM documents 
WHERE id = 'doc_c79bf773669146debf28c688bb6b3e64';
```

**Database Row Output:**
```
-[ RECORD 1 ]-+--------------------------------------------------------------------------------------
id            | doc_c79bf773669146debf28c688bb6b3e64
tenant_id     | tenant_acme
title         | TechCorp Master Service Agreement 2026
snippet       | CONFIDENTIAL MSA AGREEMENT. TechCorp hereby agrees to all standard provisions of...
metadata      | {
              |   "staged_by": "admin", 
              |   "original_filename": "techcorp_msa_2026.txt", 
              |   "storage_provider": "local_permanent_store", 
              |   "upload_type": "local_ingest_copy", 
              |   "bucket": "local_document_vault", 
              |   "key": "tenant_acme/doc_c79bf773669146debf28c688bb6b3e64_techcorp_msa_2026.txt", 
              |   "s3_url": "file:///Users/tusharsubhraroy/Documents/TestRunner/data/s3_storage/tenant_acme/doc_c79bf773669146debf28c688bb6b3e64_techcorp_msa_2026.txt", 
              |   "http_url": "file:///Users/tusharsubhraroy/Documents/TestRunner/data/s3_storage/tenant_acme/doc_c79bf773669146debf28c688bb6b3e64_techcorp_msa_2026.txt", 
              |   "file_size_bytes": 145020
              | }
status        | active
es_indexed    | t
updated_at    | 2026-05-18 00:24:02.84231+05:30
```

---

#### B. Elasticsearch Index Document Sample

This is the exact JSON structure indexed inside the tenant's individual Elasticsearch index (e.g. `docsearch_tenant_acme`). The content is fully indexed for TF-IDF / BM25 term searches, and S3-compatible simulated URLs are recorded for metadata retrieval:

```json
{
  "title": "TechCorp Master Service Agreement 2026",
  "content": "CONFIDENTIAL MSA AGREEMENT. TechCorp hereby agrees to all standard provisions of corporate compliance and compliance audits for year 2026. Both parties agree to maintain confidentiality of all proprietary information shared...",
  "document_type": "contract",
  "tags": ["staged", "msa", "queue"],
  "metadata": {
    "staged_by": "admin",
    "original_filename": "techcorp_msa_2026.txt",
    "storage_provider": "local_permanent_store",
    "upload_type": "local_ingest_copy",
    "bucket": "local_document_vault",
    "key": "tenant_acme/doc_c79bf773669146debf28c688bb6b3e64_techcorp_msa_2026.txt",
    "s3_url": "file:///Users/tusharsubhraroy/Documents/TestRunner/data/s3_storage/tenant_acme/doc_c79bf773669146debf28c688bb6b3e64_techcorp_msa_2026.txt",
    "http_url": "file:///Users/tusharsubhraroy/Documents/TestRunner/data/s3_storage/tenant_acme/doc_c79bf773669146debf28c688bb6b3e64_techcorp_msa_2026.txt",
    "file_size_bytes": 145020
  },
  "created_at": "2026-05-18T00:23:53.12543Z"
}
```

---

#### C. Local File Storage Directory Structures

To ensure proper hygiene and separation of volatile staging buffers from long-term storage, directories inside the repository are structured as follows:

```
workspace-root/
└── data/
    ├── local_storage/               <-- Temporary volatile staging ground
    │   └── tenant_acme/
    │       └── [Empty after ingestion worker finishes processing]
    │
    └── s3_storage/                  <-- Permanent, durable document vault
        └── tenant_acme/
            └── doc_c79bf773669146debf28c688bb6b3e64_techcorp_msa_2026.txt
```

*   **Temporary Staging Copy:** Saved during the API request. Automatically **deleted** by the worker upon successful copy to the permanent vault.
*   **Permanent Vault File:** Stored securely inside the repository's `data/s3_storage/{tenant_id}/` folder. Partitioned by tenant to guarantee simple compliance backups and clean operational separations.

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
*   **Design Choice:** The system supports files up to the maximum single-request limit of **5 GB** via S3 direct upload, and up to **5 TB** via S3 Multipart Upload.
*   **API Staging Limit:** For local prototyping and server safety, a 100 MB upload threshold is configured in the staging endpoint.

#### 2. How are files ingested into S3, and what are the size limits?
*   **Staging & Local Buffer:** File uploads are buffered locally inside a folder in the repository (`data/local_storage`) and then processed asynchronously using a local Redis Queue task.
*   **S3 Ingestion Guidelines & Limits:**
    - **Single PutObject Upload Limit:** **5 GB**.
    - **Multipart Ingestion Limit:** **5 TB** (Max 10,000 parts, part size between 5 MB and 5 GB).
    - **Threshold Routing:**
      - For files **under 100 MB**, the background worker performs a direct S3 upload (`PutObject` via `boto3.s3.transfer.upload_file`) to optimize connection overhead.
      - For files **100 MB or larger**, the worker initiates S3 Multipart Upload, splitting the file into 10 MB chunks and uploading them in parallel. If any part fails, it safely calls `abort_multipart_upload` to clean up incomplete parts in S3, avoiding residual storage charges in AWS.
*   **Storage Strategy:** The binary file is durably stored in the S3 object store, while PostgreSQL holds the S3 URI metadata, and Elasticsearch tokenizes the extracted text, achieving decoupling between binary storage, relational metadata, and full-text index.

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

