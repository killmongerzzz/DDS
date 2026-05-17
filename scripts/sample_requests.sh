#!/bin/bash
# ============================================
# Sample API Requests for Document Search Service
# ============================================
# Usage: ./scripts/sample_requests.sh
# Make sure the service is running: docker-compose up

BASE_URL="${1:-http://localhost:8000}"
TENANT="tenant_acme"

echo "============================================"
echo "  Document Search Service — API Examples"
echo "  Base URL: $BASE_URL"
echo "  Tenant: $TENANT"
echo "============================================"
echo ""

# ---- 1. Health Check ----
echo "--- 1. Health Check ---"
curl -s "$BASE_URL/api/v1/health" | python3 -m json.tool 2>/dev/null || curl -s "$BASE_URL/api/v1/health"
echo ""
echo ""

# ---- 2. Create a Document ----
echo "--- 2. Create a Document ---"
DOC_RESPONSE=$(curl -s -X POST "$BASE_URL/api/v1/documents" \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: $TENANT" \
  -d '{
    "title": "Master Service Agreement - TechCorp 2025",
    "content": "This Master Service Agreement is entered into between Acme Legal Corp and TechCorp Inc. The agreement governs the provision of legal services including corporate advisory, compliance review, and litigation support. Both parties agree to maintain confidentiality of all proprietary information shared during the course of this engagement. The term of this agreement shall be two years from the effective date, with an option to renew for additional one-year periods. Compensation shall be based on the fee schedule attached as Exhibit A.",
    "document_type": "contract",
    "tags": ["corporate", "technology", "confidential"],
    "metadata": {
      "author": "Sarah Chen",
      "department": "Corporate Law",
      "client": "TechCorp Inc.",
      "case_number": "CASE-2025-4521",
      "priority": "high"
    }
  }')
echo "$DOC_RESPONSE" | python3 -m json.tool 2>/dev/null || echo "$DOC_RESPONSE"
DOC_ID=$(echo "$DOC_RESPONSE" | python3 -c "import sys, json; print(json.load(sys.stdin)['id'])" 2>/dev/null)
echo ""
echo ""

# ---- 3. Create Another Document ----
echo "--- 3. Create Another Document ---"
curl -s -X POST "$BASE_URL/api/v1/documents" \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: $TENANT" \
  -d '{
    "title": "Q4 2025 Compliance Review Report",
    "content": "This quarterly compliance review covers all regulatory requirements applicable to the organization. Key findings include improved adherence to data protection regulations, successful completion of anti-money laundering training, and minor gaps in vendor risk management documentation. The compliance team recommends implementing automated monitoring for third-party vendor compliance certificates. Overall compliance score improved from 87% to 93% compared to the previous quarter.",
    "document_type": "report",
    "tags": ["compliance", "regulatory", "quarterly"],
    "metadata": {
      "author": "Michael Roberts",
      "department": "Compliance",
      "priority": "medium"
    }
  }' | python3 -m json.tool 2>/dev/null
echo ""
echo ""

# ---- 3b. Upload and Ingest a Document File ----
echo "--- 3b. Upload and Ingest a Document File ---"
echo "Creating staging contract file..."
echo "CONFIDENTIAL MSA AGREEMENT. This is a local file staged inside the repository to test Redis Queue ingestion to S3. TechCorp hereby agrees to all standard provisions of corporate compliance and compliance audits for year 2026." > msa_staging_test.txt

UPLOAD_RESPONSE=$(curl -s -X POST "$BASE_URL/api/v1/documents/upload" \
  -H "X-Tenant-ID: $TENANT" \
  -F "file=@msa_staging_test.txt" \
  -F "title=Staged MSA Corporate Contract" \
  -F "document_type=contract" \
  -F "tags=staged, msa, queue" \
  -F "metadata={\"department\":\"Legal Ops\",\"tier\":\"gold\"}")
echo "$UPLOAD_RESPONSE" | python3 -m json.tool 2>/dev/null || echo "$UPLOAD_RESPONSE"
rm msa_staging_test.txt
echo ""
echo ""

# ---- 4. Get Document by ID ----
if [ -n "$DOC_ID" ]; then
  echo "--- 4. Get Document by ID: $DOC_ID ---"
  curl -s "$BASE_URL/api/v1/documents/$DOC_ID" \
    -H "X-Tenant-ID: $TENANT" | python3 -m json.tool 2>/dev/null
else
  echo "--- 4. Skipped (no document ID captured) ---"
fi
echo ""
echo ""

# ---- 5. Search Documents ----
echo "--- 5. Search: 'compliance review' ---"
curl -s "$BASE_URL/api/v1/search?q=compliance+review&size=5" \
  -H "X-Tenant-ID: $TENANT" | python3 -m json.tool 2>/dev/null
echo ""
echo ""

# ---- 6. Search with Type Filter ----
echo "--- 6. Search with Type Filter: 'agreement' (type=contract) ---"
curl -s "$BASE_URL/api/v1/search?q=agreement&type=contract&size=5" \
  -H "X-Tenant-ID: $TENANT" | python3 -m json.tool 2>/dev/null
echo ""
echo ""

# ---- 7. Search with Fuzzy Matching (Typo Tolerance) ----
echo "--- 7. Fuzzy Search: 'complianse' (intentional typo) ---"
curl -s "$BASE_URL/api/v1/search?q=complianse&fuzziness=AUTO&size=5" \
  -H "X-Tenant-ID: $TENANT" | python3 -m json.tool 2>/dev/null
echo ""
echo ""

# ---- 8. Search Different Tenant ----
echo "--- 8. Search Different Tenant (tenant_globex) ---"
curl -s "$BASE_URL/api/v1/search?q=compliance&size=5" \
  -H "X-Tenant-ID: tenant_globex" | python3 -m json.tool 2>/dev/null
echo ""
echo ""

# ---- 9. Test Missing Tenant Header ----
echo "--- 9. Test Missing Tenant Header (should return 400) ---"
curl -s "$BASE_URL/api/v1/search?q=test" | python3 -m json.tool 2>/dev/null
echo ""
echo ""

# ---- 10. Test Invalid Tenant ----
echo "--- 10. Test Invalid Tenant (should return 403) ---"
curl -s "$BASE_URL/api/v1/search?q=test" \
  -H "X-Tenant-ID: tenant_invalid" | python3 -m json.tool 2>/dev/null
echo ""
echo ""

# ---- 11. Delete Document ----
if [ -n "$DOC_ID" ]; then
  echo "--- 11. Delete Document: $DOC_ID ---"
  curl -s -X DELETE "$BASE_URL/api/v1/documents/$DOC_ID" \
    -H "X-Tenant-ID: $TENANT" | python3 -m json.tool 2>/dev/null
else
  echo "--- 11. Skipped (no document ID captured) ---"
fi
echo ""
echo ""

# ---- 12. Verify Deletion ----
if [ -n "$DOC_ID" ]; then
  echo "--- 12. Verify Deletion (should return 404) ---"
  curl -s "$BASE_URL/api/v1/documents/$DOC_ID" \
    -H "X-Tenant-ID: $TENANT" | python3 -m json.tool 2>/dev/null
fi
echo ""
echo ""
echo "============================================"
echo "  Done! Visit $BASE_URL/docs for Swagger UI"
echo "============================================"
