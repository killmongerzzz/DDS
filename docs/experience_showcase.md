# Enterprise Experience Showcase

**Author:** Tushar Subhra Roy  
**Date:** May 2026

---

## 1. A Distributed System I've Built — Scale & Impact

At Leadsquared, I architected and built a Universal SMS Connector Platform that allowed onboarding any communication provider through a configurable integration framework instead of writing custom integrations for every vendor. The platform supported one-to-one messaging, bulk campaigns, workflow automation, and marketplace-style plug-and-play integrations across multiple tenants and business use cases.

One of the biggest challenges was dealing with provider-specific APIs, retries, rate limits, delivery guarantees, template inconsistencies, and webhook reliability while still exposing a unified abstraction layer to internal teams. We designed the system around async queue-driven processing, configurable provider adapters, idempotent event handling, and centralized observability pipelines.

The platform eventually processed nearly 10 crore messages at scale and enabled onboarding ~30 providers in ~30 days, significantly reducing integration effort and accelerating marketplace expansion.
---

## 2. A Performance Optimization — Significant Improvements

At Medibuddy, I worked on optimizing high-volume fulfillment and claims workflows that were heavily dependent on unreliable third-party APIs and operationally expensive manual intervention. The system suffered from cascading retries, duplicated workflows, inconsistent transaction states, and slow reconciliation processes, directly contributing to large-scale revenue leakage.

I redesigned critical flows using asynchronous processing, idempotent transaction handling, smarter retry orchestration, reconciliation pipelines, and observability-driven debugging. We also introduced operational alerting and real-time monitoring to identify failure patterns faster instead of relying on delayed manual analysis.

These optimizations stabilized the platform, reduced fulfillment turnaround time from 24 hours to 6 hours, improved fulfillment rates from 46% to 85%, and reduced revenue leakage from approximately ₹10 Cr/month to ~₹40K/month.
---

## 3. A Critical Production Incident — Resolution

One of the most intense production incidents I handled was during the stabilization of Medibuddy’s claims and fulfillment platform. Multiple unreliable third-party provider APIs were silently failing or behaving inconsistently, causing orders to get stuck in broken intermediate states and resulting in significant revenue leakage and operational overhead.

The immediate challenge was that we lacked sufficient visibility into order-level failures. To stabilize the system quickly, I introduced real-time Slack alerting pipelines, operational recovery scripts, and manual reconciliation tooling so we could continuously identify and patch broken flows in production. For several weeks, the process involved rapid debug → fix → deploy → observe cycles, sometimes with late-night production releases to stop ongoing failures.

Over time, we used the operational data and failure telemetry to redesign critical workflows with better retry handling, reconciliation, async processing, and observability. The platform eventually stabilized and became one of the highest-impact operational recoveries I’ve worked on.

---

## 4. An Architectural Decision — Balancing Trade-offs

At Interface.ai, while building a unified self-serve configuration and AI enablement platform, I had to make a key architectural decision around centralized governance versus team-level flexibility.

The ideal approach from a platform perspective was to aggressively standardize configuration management, secrets handling, deployment patterns, and environment structures across all teams. However, different product teams had varying operational requirements, release cadences, and legacy dependencies, so enforcing rigid abstractions would have slowed engineering velocity significantly.

I proposed a layered architecture approach:

strongly standardized security, RBAC, auditability, and versioning primitives
while allowing controlled flexibility at service and workflow boundaries

This approach balanced operational safety with developer autonomy. It reduced configuration drift and manual operational overhead while still allowing product teams to move independently without constant platform-team intervention.

---

## 5. AI Tool Usage in This Assessment

This assessment was completed with the assistance of AI coding tools, specifically:

- **Claude (Anthropic)** — Used for architectural design discussion, code generation, and documentation drafting. The AI was particularly helpful for scaffolding boilerplate code (Docker Compose, Pydantic models, test fixtures) and generating the comprehensive documentation. All architectural decisions and trade-off analyses were directed by my own experience and judgment.

- **Workflow:** I provided high-level architectural direction and design constraints, then used AI to accelerate implementation of the decided-upon patterns. I reviewed and modified all generated code to ensure correctness and consistency.

The AI tool saved approximately 40-50% of implementation time, primarily in boilerplate generation and documentation formatting, while all design decisions, architecture choices, and trade-off analyses reflect my own engineering experience.
