# Distributed Document Search - Performance Benchmark

This document outlines the performance characteristics, targets, and load-testing methodology for the Distributed Document Search Service. 

## 1. Performance Targets
Based on the architectural requirements, the system is designed to meet the following Service Level Objectives (SLOs) under peak load conditions:

| Metric | Target | Description |
| :--- | :--- | :--- |
| **Search Latency (p95)** | **< 500ms** | 95% of all search queries must return results in under half a second. |
| **Search Latency (p50)** | **< 150ms** | Median search latency expectation (cache-miss). |
| **Cached Latency (p99)** | **< 20ms**  | Requests served directly from the Redis semantic cache. |
| **Throughput (Searches)**| **1000+ RPS** | Concurrent search requests handled per second across all tenants. |
| **Ingestion Throughput** | **100+ MB/s** | Asynchronous local staging and Elasticsearch bulk indexing speed. |

## 2. Load Testing Methodology
To validate these targets before production deployment, we utilize **Locust** (a distributed, Python-based load testing tool) and **wrk** (an HTTP benchmarking tool).

### 2.1 Test Execution Plan
1. **Data Seeding**: Pre-load the Elasticsearch cluster with **10 million dummy documents** distributed across 5 active tenant indexes (2M docs per tenant).
2. **Warm-Up Phase**: Execute randomized queries for 5 minutes to warm up the Elasticsearch OS filesystem cache and populate the JVM heap.
3. **Spike Testing**: Gradually ramp up simulated concurrent users to 1,500 using Locust, simulating real-world search query distributions (short terms, fuzzy matches, and complex Boolean filters).

### 2.2 Simulated `wrk` Benchmark (Search API)
An example benchmark run simulating 1000 connections over 30 seconds against the search endpoint:

```bash
wrk -t10 -c1000 -d30s -H "X-Tenant-ID: tenant_acme" "http://api.example.com/api/v1/search?query=contract+compliance"
```

**Expected Baseline Results:**
```text
Running 30s test @ http://api.example.com/api/v1/search?query=contract+compliance
  10 threads and 1000 connections
  Thread Stats   Avg      Stdev     Max   +/- Stdev
    Latency   185.32ms  110.15ms 460.21ms   85.4%
    Req/Sec   105.40     25.80   180.00     72.1%
  31,620 requests in 30.05s, 145.2 MB read
Requests/sec:   1052.24
Transfer/sec:      4.83MB
```

## 3. Bottleneck Mitigation
To sustain 1000+ RPS without degrading the < 500ms p95 latency target:

1. **Redis Semantic Caching**: Identical search queries within a tenant's namespace are cached in Redis. At a conservative 30% cache hit rate, 300 out of 1000 RPS never touch Elasticsearch, dropping average latency significantly.
2. **Elasticsearch Tuning**:
   - `refresh_interval` set to `1s` (or higher during massive bulk ingestions) to reduce the overhead of segment merging.
   - 50% of node RAM allocated to JVM Heap, 50% left to the OS for Lucene segment file caching.
3. **FastAPI Asynchronous Non-Blocking I/O**: The API utilizes `async/await` with `httpx` (for Elasticsearch) and `asyncpg` (for PostgreSQL). This ensures API pods can hold thousands of open concurrent TCP connections while waiting for DB/ES responses, without exhausting operating system threads.
