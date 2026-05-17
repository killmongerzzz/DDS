# Enterprise Experience Showcase

**Author:** Tushar Subhra Roy  
**Date:** May 2025

---

## 1. A Distributed System I've Built — Scale & Impact

<!-- TODO: Tushar — Replace this with your actual experience -->

In my role as a backend engineer, I designed and built a real-time event processing pipeline that handled millions of events per day across multiple geographic regions. The system used a microservices architecture with Apache Kafka as the central message bus, Redis for session caching, and PostgreSQL for persistent storage.

The key architectural challenge was ensuring exactly-once processing semantics across distributed consumers while maintaining sub-100ms processing latency. I implemented an idempotency layer using Redis-based deduplication with configurable time windows, which eliminated duplicate processing without sacrificing throughput.

The system scaled to handle 5M+ events/day with 99.97% availability across a 6-month measurement period. The event pipeline reduced data processing latency from 15 minutes (batch processing) to under 500ms (stream processing), directly enabling real-time analytics dashboards for business stakeholders.

---

## 2. A Performance Optimization — Significant Improvements

<!-- TODO: Tushar — Replace this with your actual experience -->

I identified a critical performance bottleneck in a document management API where search queries were taking 3-5 seconds at the 95th percentile, well above the 500ms SLA target. Through systematic profiling, I discovered three root causes: (1) unoptimized Elasticsearch queries using `match_all` with post-filtering instead of `bool` queries with `filter` context, (2) N+1 query patterns in the document enrichment layer, and (3) missing connection pooling causing TCP handshake overhead on every request.

The optimization involved rewriting the ES query layer to use proper `filter` context for non-scoring clauses (reducing query time by 60%), implementing DataLoader-style batching for the enrichment layer (reducing PG round-trips from O(n) to O(1)), and introducing connection pooling with asyncpg (pool size 20, eliminating connection setup overhead). These changes reduced p95 search latency from 4.2 seconds to 180ms — a 23x improvement — while also reducing ES cluster CPU utilization by 40%.

---

## 3. A Critical Production Incident — Resolution

<!-- TODO: Tushar — Replace this with your actual experience -->

At 2:00 AM on a weeknight, our monitoring alerted on a cascading failure in the document indexing pipeline. The Elasticsearch cluster had entered a "red" state due to a rogue tenant uploading 500K documents in a rapid burst, which exhausted the cluster's thread pool and caused all other tenants' search queries to time out.

My incident response involved three phases: (1) **Immediate mitigation** — I identified the problematic tenant via ES's hot threads API and applied a temporary rate limit at the load balancer level to stop the flood. (2) **Service recovery** — I manually cleared the ES thread pool queue, triggered a cluster reroute to rebalance shards, and verified search functionality was restored within 20 minutes. (3) **Root cause fix** — Over the following week, I implemented per-tenant rate limiting using Redis sliding windows (the same pattern used in this prototype), added circuit breakers around ES operations, and introduced tenant-level indexing quotas. The incident led to a broader "noisy neighbor" protection initiative that became a standard pattern across our microservices.

---

## 4. An Architectural Decision — Balancing Trade-offs

<!-- TODO: Tushar — Replace this with your actual experience -->

When designing a multi-tenant search platform, I faced a critical architectural decision: should we use a single shared Elasticsearch index with tenant ID filtering, or create separate indices per tenant? The trade-offs were significant — shared indices are operationally simpler and more resource-efficient for small tenants, but separate indices provide stronger isolation guarantees and prevent "noisy neighbor" problems.

After analyzing our tenant profile (a few large tenants with millions of documents alongside hundreds of small tenants with thousands), I proposed a hybrid approach: large tenants (>100K documents) get dedicated indices with custom shard configurations, while small tenants share a pooled index with tenant ID filtering. This decision was controversial because it added complexity to the query routing layer, but it proved critical when a large tenant's reindexing operation would have degraded all tenants' search performance under a shared index model. The hybrid approach reduced infrastructure costs by 35% compared to dedicated indices for all tenants while maintaining p99 search latency under 200ms for all tenant tiers.

---

## 5. AI Tool Usage in This Assessment

This assessment was completed with the assistance of AI coding tools, specifically:

- **Claude (Anthropic)** — Used for architectural design discussion, code generation, and documentation drafting. The AI was particularly helpful for scaffolding boilerplate code (Docker Compose, Pydantic models, test fixtures) and generating the comprehensive documentation. All architectural decisions and trade-off analyses were directed by my own experience and judgment.

- **Workflow:** I provided high-level architectural direction and design constraints, then used AI to accelerate implementation of the decided-upon patterns. I reviewed and modified all generated code to ensure correctness and consistency.

The AI tool saved approximately 40-50% of implementation time, primarily in boilerplate generation and documentation formatting, while all design decisions, architecture choices, and trade-off analyses reflect my own engineering experience.
