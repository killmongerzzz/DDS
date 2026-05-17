#!/usr/bin/env python3
"""
Performance benchmark for the Document Search Service.
Tests concurrent search performance and measures latency percentiles.

Run: docker-compose exec api python scripts/benchmark.py
Or from host: python scripts/benchmark.py --host http://localhost:8000
"""

import sys
import time
import asyncio
import statistics
import argparse

import httpx

# Search queries to benchmark
QUERIES = [
    "compliance review", "merger agreement", "employment contract",
    "financial report", "litigation strategy", "regulatory filing",
    "intellectual property", "confidentiality agreement", "risk assessment",
    "environmental impact", "settlement terms", "corporate governance",
    "audit findings", "tax implications", "data protection",
    "lease agreement", "patent portfolio", "due diligence",
    "board meeting", "securities filing",
]

TENANTS = ["tenant_acme", "tenant_globex", "tenant_initech"]


async def run_single_search(client: httpx.AsyncClient, base_url: str, query: str, tenant: str) -> float:
    """Execute a single search and return latency in ms."""
    start = time.perf_counter()
    try:
        response = await client.get(
            f"{base_url}/api/v1/search",
            params={"q": query, "size": 10},
            headers={"X-Tenant-ID": tenant},
            timeout=10.0,
        )
        elapsed = (time.perf_counter() - start) * 1000

        if response.status_code == 200:
            return elapsed
        else:
            return -1  # Error
    except Exception:
        return -1


async def benchmark_concurrency(base_url: str, concurrency: int, total_requests: int) -> dict:
    """Run benchmark at a given concurrency level."""
    latencies = []
    errors = 0

    async with httpx.AsyncClient() as client:
        semaphore = asyncio.Semaphore(concurrency)

        async def bounded_search():
            nonlocal errors
            async with semaphore:
                query = QUERIES[len(latencies) % len(QUERIES)]
                tenant = TENANTS[len(latencies) % len(TENANTS)]
                latency = await run_single_search(client, base_url, query, tenant)
                if latency < 0:
                    errors += 1
                else:
                    latencies.append(latency)

        tasks = [bounded_search() for _ in range(total_requests)]
        start = time.perf_counter()
        await asyncio.gather(*tasks)
        total_time = time.perf_counter() - start

    if not latencies:
        return {"error": "All requests failed"}

    latencies.sort()
    return {
        "concurrency": concurrency,
        "total_requests": total_requests,
        "successful": len(latencies),
        "errors": errors,
        "total_time_s": round(total_time, 2),
        "rps": round(len(latencies) / total_time, 1),
        "p50_ms": round(latencies[int(len(latencies) * 0.50)], 1),
        "p95_ms": round(latencies[int(len(latencies) * 0.95)], 1),
        "p99_ms": round(latencies[int(len(latencies) * 0.99)], 1),
        "avg_ms": round(statistics.mean(latencies), 1),
        "min_ms": round(min(latencies), 1),
        "max_ms": round(max(latencies), 1),
    }


async def run_benchmark(base_url: str):
    """Run benchmarks at multiple concurrency levels."""
    print(f"\n{'='*70}")
    print(f"  Document Search Service — Performance Benchmark")
    print(f"  Target: {base_url}")
    print(f"{'='*70}\n")

    # Verify service is up
    async with httpx.AsyncClient() as client:
        try:
            resp = await client.get(f"{base_url}/api/v1/health", timeout=5.0)
            if resp.status_code != 200:
                print("  ✗ Service is not healthy. Aborting.")
                return
            print("  ✓ Service is healthy\n")
        except Exception as e:
            print(f"  ✗ Cannot connect to service: {e}")
            return

    # Benchmark configurations
    configs = [
        (10, 100),    # 10 concurrent, 100 total
        (50, 500),    # 50 concurrent, 500 total
        (100, 1000),  # 100 concurrent, 1000 total
        (200, 2000),  # 200 concurrent, 2000 total
    ]

    print(f"  {'Concurrency':>12} | {'Requests':>10} | {'RPS':>8} | {'p50':>8} | {'p95':>8} | {'p99':>8} | {'Errors':>7}")
    print(f"  {'-'*12}-+-{'-'*10}-+-{'-'*8}-+-{'-'*8}-+-{'-'*8}-+-{'-'*8}-+-{'-'*7}")

    results = []
    for concurrency, total in configs:
        result = await benchmark_concurrency(base_url, concurrency, total)
        results.append(result)

        if "error" in result:
            print(f"  {concurrency:>12} | {'FAILED':>10}")
        else:
            p95_marker = "✓" if result["p95_ms"] < 500 else "✗"
            print(
                f"  {result['concurrency']:>12} | "
                f"{result['total_requests']:>10} | "
                f"{result['rps']:>7.1f} | "
                f"{result['p50_ms']:>6.1f}ms | "
                f"{result['p95_ms']:>6.1f}ms {p95_marker} | "
                f"{result['p99_ms']:>6.1f}ms | "
                f"{result['errors']:>7}"
            )

    # Summary
    print(f"\n  Target: p95 < 500ms")
    passed = all(r.get("p95_ms", 999) < 500 for r in results if "error" not in r)
    print(f"  Result: {'✓ PASSED' if passed else '✗ FAILED'}")
    print(f"{'='*70}\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Benchmark Document Search Service")
    parser.add_argument("--host", default="http://localhost:8000", help="Service URL")
    args = parser.parse_args()

    asyncio.run(run_benchmark(args.host))
