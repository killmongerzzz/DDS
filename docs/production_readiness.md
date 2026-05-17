# Production Readiness Analysis

## Distributed Document Search Service

**Author:** Tushar Subhra Roy  
**Date:** May 2026

---

## 1. Scalability — Handling 100x Growth

### Current State
- 100K documents across 3 tenants
- Single-node Elasticsearch, PostgreSQL, Redis
- ~1,000 RPS capability on local hardware

### Scaling to 10M+ Documents & 100K RPS

#### Elasticsearch Scaling
```
Current:  1 node, 1 shard/index, 0 replicas
Target:   3-5 node cluster, sharded indices, 1-2 replicas

Strategy:
├── Shard sizing: ~20-30GB per shard (ES best practice)
├── Large tenants: 5-10 shards per index (time-based or hash-based)
├── Small tenants: 1-2 shards (avoid over-sharding)
├── Read replicas: 1-2 replicas per index for search throughput
├── Hot-warm-cold: Move older documents to warm/cold nodes
└── Index lifecycle: Auto-rollover indices by size/age
```

#### PostgreSQL Scaling
- **Read replicas** for document metadata reads (Patroni for HA)
- **Connection pooling** via PgBouncer (10K+ concurrent connections)
- **Partitioning** by `tenant_id` for large tenants
- **Archive strategy**: Move soft-deleted docs to cold storage after 90 days

#### Redis Scaling
- **Redis Cluster** for horizontal scaling (6+ nodes with sharding)
- **Separate instances** for cache vs. rate limiting vs. task broker
- **Read replicas** for high-throughput cache reads

#### Application Layer
- **Horizontal pod scaling** behind a load balancer (K8s HPA)
- **Auto-scaling** based on CPU utilization and request latency
- **Connection pooling** at every layer (PG: 20-50 per instance, Redis: 10-20)

### Cost Optimization
- **Tiered storage** in ES: SSD for hot data, HDD for warm/cold
- **Spot instances** for Celery workers (tolerates interruption)
- **Reserved instances** for steady-state ES/PG/Redis nodes
- **Compression** enabled on ES indices (~30-40% storage reduction)
- **Document deduplication** at the content hash level

---

## 2. Resilience — Fault Tolerance Strategy

### Circuit Breakers

```python
# Example: Circuit breaker for Elasticsearch
# Using pybreaker library (production implementation)

class ESCircuitBreaker:
    FAILURE_THRESHOLD = 5       # Open after 5 consecutive failures
    RECOVERY_TIMEOUT = 30       # Try again after 30 seconds
    EXPECTED_EXCEPTION = ConnectionError

    # States: CLOSED → OPEN → HALF-OPEN → CLOSED
    # CLOSED: Normal operation, counting failures
    # OPEN: All requests fail-fast, return cached/fallback
    # HALF-OPEN: Allow one test request through
```

**Implementation points:**
- ES search: Fall back to PostgreSQL full-text search (pg_trgm) during ES outage
- Redis cache: Bypass cache and hit ES directly
- PostgreSQL: Queue writes in Redis, replay when PG recovers

### Retry Strategy

| Operation | Strategy | Max Retries | Backoff |
|-----------|----------|:-----------:|---------|
| ES indexing | Exponential + jitter | 3 | 1s, 2s, 4s |
| PG writes | Immediate + exponential | 3 | 100ms, 500ms, 2s |
| Celery tasks | Exponential | 3 | 30s, 60s, 120s |
| Redis cache | No retry (fail-open) | 0 | — |
| S3 Ingestion | Exponential with failover | 3 | 15s, 30s, 60s |

### S3 Ingestion & Storage Resilience
To ensure zero document loss and high durability under heavy load or network partitions:
1. **Local Repository Buffer:** Document uploads are buffered inside the local repository staging directory (`data/local_storage`). This local copy serves as a hot-standby copy before S3 transfer completes, and acts as a local cache.
2. **S3 Multipart Upload Safety:** For documents $\ge$ 100 MB, the background job executes a multi-part upload. If any part fails repeatedly, the worker executes `abort_multipart_upload`, which cleans up all uploaded segments, avoiding AWS ghost charges.
3. **Resilient Local Directory Fallback:** If the S3 container/endpoint goes offline, the worker gracefully falls back to storing the document in a dedicated local subdirectory (`data/s3_storage`), marking it as `local_simulated_s3` in the PostgreSQL database. This ensures complete platform availability even if AWS S3 goes down.

### Failover Mechanisms

```
Elasticsearch:
  Primary Cluster ──failover──> Read Replica Cluster
  If both down ──fallback──> PostgreSQL pg_trgm search (degraded)

PostgreSQL:
  Primary ──streaming replication──> Standby (auto-promote via Patroni)
  Connection via PgBouncer (auto-reconnect to new primary)

Redis:
  Redis Sentinel for automatic failover
  Application uses connection string with sentinel support
  Cache misses are non-fatal (graceful degradation)
```

---

## 3. Security

### Authentication & Authorization

```
Production Auth Flow:
  Client → API Gateway → JWT Validation → RBAC Check → Business Logic

JWT Claims:
{
  "sub": "user_123",
  "tenant_id": "tenant_acme",
  "roles": ["admin", "search", "upload"],
  "exp": 1700000000
}

RBAC Roles:
  admin  → Full CRUD + tenant config
  editor → Create, update, delete documents
  search → Search and read only
  viewer → Read specific documents only
```

### Encryption

| Layer | Mechanism |
|-------|-----------|
| In transit | TLS 1.3 everywhere (API ↔ Client, API ↔ ES, API ↔ PG) |
| At rest (ES) | dm-crypt / LUKS on ES data volumes |
| At rest (PG) | pgcrypto for sensitive fields, TDE with pg_tde |
| At rest (Redis) | Redis 7 encryption at rest + ACLs |
| Secrets | HashiCorp Vault / AWS Secrets Manager (not env vars) |

### API Security

- **Input validation**: Pydantic models with strict type checking
- **SQL injection**: Parameterized queries via asyncpg ($1, $2 notation)
- **XSS prevention**: Content-Type enforcement, no HTML rendering
- **Rate limiting**: Per-tenant sliding window (prevents abuse)
- **Request size limits**: 10MB max body size
- **CORS**: Restricted to known origins in production
- **Security headers**: HSTS, X-Content-Type-Options, X-Frame-Options
- **Audit logging**: All write operations logged with tenant/user context

### Compliance Considerations (GDPR, SOC2)
- **Data residency**: Tenant data can be pinned to specific regions (per-tenant ES cluster)
- **Right to erasure**: Hard-delete endpoint for GDPR compliance (bypasses soft-delete)
- **Audit trail**: Immutable audit log for all document operations
- **Data minimization**: Configurable field-level encryption for sensitive content

---

## 4. Observability

### Metrics (Prometheus + Grafana)

```
# Business Metrics
docsearch_documents_indexed_total{tenant}       # Documents indexed
docsearch_search_requests_total{tenant, status}  # Search request count
docsearch_search_latency_seconds{tenant, p50/p95/p99}  # Search latency

# Infrastructure Metrics
docsearch_es_cluster_health{status}             # ES cluster status
docsearch_pg_connection_pool_size{active/idle}  # PG pool utilization
docsearch_redis_hit_rate{cache_type}            # Cache hit ratio
docsearch_rate_limit_exceeded_total{tenant}     # Rate limit violations

# SLA Metrics
docsearch_availability_ratio                     # Uptime percentage
docsearch_error_rate{status_code}               # Error rate by status
```

### Structured Logging

```json
{
  "timestamp": "2026-05-17T10:30:00Z",
  "level": "INFO",
  "service": "docsearch-api",
  "trace_id": "abc123def456",
  "span_id": "789ghi",
  "tenant_id": "tenant_acme",
  "operation": "search",
  "query": "compliance review",
  "results_count": 42,
  "took_ms": 15,
  "cache_hit": false
}
```

**Log aggregation:** ELK Stack (Elasticsearch + Logstash + Kibana) or Grafana Loki

### Distributed Tracing (OpenTelemetry)

```
Trace: search_request (total: 18ms)
├── Span: rate_limit_check (2ms)         → Redis
├── Span: cache_lookup (1ms)             → Redis (MISS)
├── Span: elasticsearch_search (12ms)    → ES
│   ├── Span: build_query (0.5ms)
│   └── Span: execute_query (11.5ms)
├── Span: cache_write (1ms)              → Redis
└── Span: response_serialization (2ms)
```

### Alerting Rules
| Alert | Condition | Severity |
|-------|-----------|----------|
| High search latency | p95 > 500ms for 5 min | P2 |
| ES cluster red | Cluster status = red | P1 |
| PG connection exhaustion | Active connections > 80% pool | P2 |
| High error rate | 5xx rate > 1% for 5 min | P1 |
| Rate limit abuse | Same tenant hitting limits repeatedly | P3 |

---

## 5. Performance Optimization

### Elasticsearch Optimization

- **Index settings**: Appropriate shard sizing (20-30GB per shard)
- **Mapping optimization**: `keyword` for exact match, `text` for full-text search
- **Query optimization**: Use `filter` context (cacheable) instead of `must` for non-scoring clauses
- **Field boosting**: Title (3x) > Tags (2x) > Content (1x) for relevance
- **Slow query log**: Enable `index.search.slowlog.threshold.query.warn: 500ms`
- **Refresh interval**: `1s` default, increase to `30s` during bulk imports
- **Force merge**: Schedule off-peak force-merge for read-heavy indices
- **Codec**: Use `best_compression` for cold indices

### PostgreSQL Optimization

- **Connection pooling**: PgBouncer in transaction mode
- **Index strategy**: Covering indexes for frequent queries
- **Query optimization**: `EXPLAIN ANALYZE` on all critical queries
- **Vacuum strategy**: Aggressive autovacuum for high-write tables
- **Prepared statements**: Reduce query planning overhead

### Application-Level Optimization

- **Async I/O**: FastAPI with uvicorn (4 workers × 100 async connections)
- **Connection pooling**: asyncpg pool (min 5, max 20 per worker)
- **Response streaming**: Stream large result sets instead of buffering
- **Batch operations**: Bulk ES API for multi-document operations
- **Lazy loading**: Don't fetch `content` field in search results (only metadata)

---

## 6. Operations

### Deployment Strategy — Blue-Green

```
                    Load Balancer
                    ┌────┴────┐
              ┌─────▼───┐ ┌──▼──────┐
              │ Blue     │ │ Green   │
              │ (v1.0)   │ │ (v1.1)  │
              │ ACTIVE   │ │ STANDBY │
              └──────────┘ └─────────┘

Deployment Steps:
1. Deploy v1.1 to Green environment
2. Run smoke tests against Green
3. Switch load balancer to Green
4. Monitor for 15 minutes
5. If issues: instant rollback to Blue
6. If stable: decommission Blue
```

### Zero-Downtime Updates

- **Rolling updates**: Kubernetes rolling deployment (maxUnavailable: 0)
- **Database migrations**: Backward-compatible only (additive changes, no column drops)
- **ES index migrations**: Reindex API with alias switching
- **Feature flags**: Gradual rollout of new features per tenant

### Backup & Recovery

| Component | Backup Frequency | Retention | RPO | RTO |
|-----------|:----------------:|:---------:|:---:|:---:|
| PostgreSQL | Hourly (WAL) + Daily (full) | 30 days | 1 hour | 30 min |
| Elasticsearch | Daily snapshots | 14 days | 24 hours | 2 hours |
| Redis | AOF + RDB every 15 min | 7 days | 15 min | 5 min |

**Disaster recovery:**
- PG: Point-in-time recovery (PITR) from WAL archives
- ES: Snapshot restore to new cluster
- Redis: Rebuild from PG/ES (cache is non-authoritative)

---

## 7. SLA Considerations — Achieving 99.95% Availability

### Availability Budget
- 99.95% = **21.9 minutes of downtime per month**

### Architecture for 99.95%

```
Multi-AZ Deployment:
  AZ-1: API (2 pods) + ES (1 data node) + PG Primary + Redis Primary
  AZ-2: API (2 pods) + ES (1 data node) + PG Standby + Redis Replica
  AZ-3: API (1 pod)  + ES (1 data node) + PG Standby + Redis Replica

Any single AZ failure → 0 downtime (auto-failover)
```

### Key SLA Mechanisms

| Mechanism | Contribution |
|-----------|-------------|
| Multi-AZ deployment | Survives AZ failures |
| Health checks + auto-restart | Recovers from process crashes (< 30s) |
| Circuit breakers | Prevents cascade failures |
| Graceful degradation | Serves cached results when ES is down |
| Blue-green deployments | Zero-downtime releases |
| Auto-scaling | Handles traffic spikes without degradation |
| Database replication | PG: streaming replication, ES: replicas |

### Monitoring for SLA

- **Uptime monitoring**: Pingdom / UptimeRobot (external)
- **SLI dashboards**: Real-time availability, latency, error rate
- **Incident response**: PagerDuty with escalation policies
- **Post-mortems**: Blameless post-mortems for every SLA-impacting incident
- **Error budgets**: Track remaining downtime budget per month
