#!/usr/bin/env python3
"""
Seed script: Generates and indexes 100K+ realistic legal documents across 3 tenants.
Run inside the Docker container:
    docker-compose exec api python scripts/seed_data.py
"""

import sys
import os
import json
import time
import random
import asyncio
import hashlib
from datetime import datetime, timedelta

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ============================================
# Document Templates (Legal Domain)
# ============================================

DOCUMENT_TYPES = ["contract", "memo", "brief", "report", "policy", "filing", "letter", "agreement"]

CONTRACT_TITLES = [
    "Master Service Agreement", "Non-Disclosure Agreement", "Employment Contract",
    "Software License Agreement", "Vendor Supply Agreement", "Lease Agreement",
    "Partnership Agreement", "Consulting Agreement", "Merger Agreement",
    "Settlement Agreement", "Franchise Agreement", "Distribution Agreement",
    "Joint Venture Agreement", "Subcontractor Agreement", "Maintenance Contract",
]

MEMO_TITLES = [
    "Quarterly Compliance Review", "Internal Audit Findings", "Policy Update Memo",
    "Litigation Strategy Summary", "Due Diligence Report", "Risk Assessment Memo",
    "Board Meeting Minutes", "Regulatory Filing Summary", "Client Advisory Memo",
    "Tax Implications Analysis", "Budget Review Memo", "Staffing Proposal",
]

BRIEF_TITLES = [
    "Motion to Dismiss", "Summary Judgment Brief", "Appeal Brief",
    "Amicus Curiae Brief", "Opposition Brief", "Reply Brief",
    "Trial Brief", "Habeas Corpus Petition", "Preliminary Injunction Brief",
]

REPORT_TITLES = [
    "Annual Compliance Report", "Financial Audit Report", "Risk Assessment Report",
    "Environmental Impact Study", "Market Analysis Report", "Due Diligence Report",
    "Incident Investigation Report", "Regulatory Impact Assessment",
]

TITLE_MAP = {
    "contract": CONTRACT_TITLES,
    "memo": MEMO_TITLES,
    "brief": BRIEF_TITLES,
    "report": REPORT_TITLES,
}

TAGS_POOL = [
    "compliance", "litigation", "corporate", "tax", "employment", "ip",
    "real-estate", "m&a", "regulatory", "finance", "privacy", "antitrust",
    "securities", "environmental", "bankruptcy", "immigration", "healthcare",
    "technology", "international", "criminal", "family-law", "contract-law",
    "urgent", "confidential", "reviewed", "pending", "archived", "draft",
]

AUTHORS = [
    "Sarah Chen", "Michael Roberts", "Priya Patel", "James Wilson",
    "Maria Garcia", "David Kim", "Jennifer Lee", "Robert Taylor",
    "Amanda Johnson", "Christopher Brown", "Emily Davis", "Daniel Martinez",
]

DEPARTMENTS = [
    "Corporate Law", "Litigation", "Compliance", "Tax Advisory",
    "M&A", "Real Estate", "Employment Law", "IP & Technology",
    "Regulatory Affairs", "Environmental Law", "Securities", "Healthcare",
]

CLIENTS = [
    "TechCorp Inc.", "Global Manufacturing Ltd.", "Healthcare Partners LLC",
    "Financial Services Group", "Real Estate Holdings Co.", "Energy Solutions Inc.",
    "Retail Enterprises", "Media & Entertainment Corp.", "Pharma Research Ltd.",
    "Construction Alliance Group", "Transportation Networks Inc.",
]

# Content generation building blocks
LEGAL_PARAGRAPHS = [
    "This agreement is entered into as of the effective date between the parties identified herein. Both parties acknowledge and agree to the terms and conditions set forth in this document, which shall govern their relationship and obligations under the law.",
    "The obligations of each party under this agreement shall commence on the effective date and continue for the term specified herein, unless earlier terminated in accordance with the termination provisions set forth below.",
    "Notwithstanding any other provision of this agreement, neither party shall be liable for any indirect, incidental, special, consequential, or punitive damages arising out of or related to this agreement.",
    "The parties agree to maintain the confidentiality of all proprietary and trade secret information disclosed during the course of this agreement. This obligation shall survive the termination of this agreement for a period of five years.",
    "In the event of a dispute arising under this agreement, the parties shall first attempt to resolve the matter through good faith negotiation. If negotiation fails, the parties agree to submit the dispute to binding arbitration.",
    "This agreement shall be governed by and construed in accordance with the laws of the state specified in the governing law section, without regard to its conflict of laws principles.",
    "The indemnifying party agrees to defend, indemnify, and hold harmless the indemnified party from and against any and all claims, damages, losses, costs, and expenses arising from the indemnifying party's breach of this agreement.",
    "All intellectual property rights in and to any work product created under this agreement shall be owned exclusively by the commissioning party, and the performing party hereby assigns all such rights.",
    "The compliance department has conducted a thorough review of all applicable regulatory requirements and has identified several areas requiring immediate attention to ensure continued compliance with federal and state regulations.",
    "Based on our analysis of the current market conditions and regulatory environment, we recommend implementing the following strategic changes to minimize risk exposure and maximize operational efficiency.",
    "The court should grant summary judgment in favor of the defendant because the plaintiff has failed to establish a genuine dispute of material fact on any element of the claims asserted in the complaint.",
    "The investigation revealed that the incident occurred due to a combination of procedural lapses and systemic failures in the quality control process. Corrective actions have been implemented to prevent recurrence.",
    "Revenue recognition policies have been updated to reflect the new accounting standards. All departments should review and implement these changes by the end of the current fiscal quarter.",
    "The proposed merger would create significant synergies in operational efficiency, market reach, and technology capabilities. Our due diligence review has identified both opportunities and risks that warrant careful consideration.",
    "Pursuant to Section 7(a) of the Employment Agreement, the Company hereby notifies the Employee of the modification to the compensation structure, effective as of the date specified in the attached addendum.",
    "The environmental impact assessment concludes that the proposed development project, with the implementation of the recommended mitigation measures, would not have a significant adverse effect on the surrounding ecosystem.",
    "The patent portfolio analysis reveals strong intellectual property protection for the core technology, with several pending applications that could further strengthen the company's competitive position in the market.",
    "Following the cybersecurity incident, a comprehensive review of data protection measures has been initiated. The preliminary findings indicate that enhanced encryption protocols and access controls are needed across all systems.",
    "The lease renewal negotiations have progressed favorably, with the landlord agreeing to a reduced base rent in exchange for a longer term commitment. The proposed terms are outlined in the attached summary.",
    "The regulatory filing has been submitted to the Securities and Exchange Commission in accordance with the prescribed timeline. A response is expected within the standard review period of 60 to 90 business days.",
]

TENANTS = ["tenant_acme", "tenant_globex", "tenant_initech"]
TENANT_DOC_DISTRIBUTION = {"tenant_acme": 0.50, "tenant_globex": 0.30, "tenant_initech": 0.20}


def generate_document(index: int, tenant_id: str) -> dict:
    """Generate a single realistic document."""
    doc_type = random.choice(DOCUMENT_TYPES)
    titles = TITLE_MAP.get(doc_type, CONTRACT_TITLES + MEMO_TITLES + REPORT_TITLES)
    base_title = random.choice(titles)

    # Add variation to title
    year = random.randint(2020, 2025)
    quarter = random.choice(["Q1", "Q2", "Q3", "Q4"])
    suffix = random.choice(["", f" - {year}", f" - {quarter} {year}", f" (Rev. {random.randint(1,5)})"])
    title = f"{base_title}{suffix}"

    # Generate content (3-8 paragraphs)
    num_paragraphs = random.randint(3, 8)
    content_parts = random.sample(LEGAL_PARAGRAPHS, min(num_paragraphs, len(LEGAL_PARAGRAPHS)))
    content = "\n\n".join(content_parts)

    # Tags
    num_tags = random.randint(1, 5)
    tags = random.sample(TAGS_POOL, num_tags)

    # Metadata
    metadata = {
        "author": random.choice(AUTHORS),
        "department": random.choice(DEPARTMENTS),
        "client": random.choice(CLIENTS),
        "case_number": f"CASE-{year}-{random.randint(1000, 9999)}",
        "priority": random.choice(["low", "medium", "high", "critical"]),
    }

    # Generate deterministic ID
    doc_id = f"doc_{hashlib.md5(f'{tenant_id}_{index}'.encode()).hexdigest()[:16]}"

    # Random date in last 2 years
    days_ago = random.randint(0, 730)
    created_at = (datetime.utcnow() - timedelta(days=days_ago)).isoformat()

    return {
        "id": doc_id,
        "title": title,
        "content": content,
        "document_type": doc_type,
        "tags": tags,
        "metadata": metadata,
        "created_at": created_at,
    }


async def seed_documents(total_count: int = 100000):
    """Generate and seed documents across all tenants."""
    from app.services.elasticsearch_service import ensure_tenant_index, bulk_index_documents, get_es_client
    from app.services.tenant_service import get_pg_pool

    print(f"\n{'='*60}")
    print(f"  Document Search Service — Data Seeder")
    print(f"  Generating {total_count:,} documents across {len(TENANTS)} tenants")
    print(f"{'='*60}\n")

    # Ensure ES indices exist
    for tenant_id in TENANTS:
        created = await ensure_tenant_index(tenant_id)
        status = "CREATED" if created else "EXISTS"
        print(f"  ES Index [{tenant_id}]: {status}")

    print()

    # Generate and bulk-index documents per tenant
    batch_size = 500
    total_indexed = 0

    for tenant_id in TENANTS:
        tenant_count = int(total_count * TENANT_DOC_DISTRIBUTION[tenant_id])
        print(f"  Seeding {tenant_count:,} documents for {tenant_id}...")

        tenant_indexed = 0
        batch = []

        for i in range(tenant_count):
            doc = generate_document(i, tenant_id)
            batch.append(doc)

            if len(batch) >= batch_size:
                result = await bulk_index_documents(tenant_id, batch)
                tenant_indexed += result["success"]
                total_indexed += result["success"]

                progress = (tenant_indexed / tenant_count) * 100
                print(f"    Progress: {tenant_indexed:,}/{tenant_count:,} ({progress:.1f}%)", end="\r")
                batch = []

        # Index remaining batch
        if batch:
            result = await bulk_index_documents(tenant_id, batch)
            tenant_indexed += result["success"]
            total_indexed += result["success"]

        print(f"    ✓ {tenant_id}: {tenant_indexed:,} documents indexed          ")

    # Also insert a subset into PostgreSQL for the API to serve
    pool = await get_pg_pool()
    pg_count = min(total_count, 5000)  # Limit PG inserts for speed
    print(f"\n  Inserting {pg_count:,} documents into PostgreSQL...")

    pg_inserted = 0
    for tenant_id in TENANTS:
        tenant_pg_count = int(pg_count * TENANT_DOC_DISTRIBUTION[tenant_id])
        async with pool.acquire() as conn:
            for i in range(tenant_pg_count):
                doc = generate_document(i, tenant_id)
                try:
                    await conn.execute(
                        "INSERT INTO documents (id, tenant_id, title, content, document_type, tags, metadata, status, es_indexed) "
                        "VALUES ($1, $2, $3, $4, $5, $6, $7, 'active', true) "
                        "ON CONFLICT (id) DO NOTHING",
                        doc["id"], tenant_id, doc["title"], doc["content"],
                        doc["document_type"], doc["tags"], json.dumps(doc["metadata"]),
                    )
                    pg_inserted += 1
                except Exception:
                    pass  # Skip duplicates
        print(f"    ✓ {tenant_id}: {tenant_pg_count} records in PostgreSQL")

    # Refresh ES indices
    client = get_es_client()
    for tenant_id in TENANTS:
        from app.config import get_settings
        settings = get_settings()
        index_name = settings.get_tenant_index(tenant_id)
        await client.indices.refresh(index=index_name)

    print(f"\n{'='*60}")
    print(f"  ✓ Seeding complete!")
    print(f"    Elasticsearch: {total_indexed:,} documents indexed")
    print(f"    PostgreSQL: {pg_inserted:,} records inserted")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 100000
    asyncio.run(seed_documents(count))
