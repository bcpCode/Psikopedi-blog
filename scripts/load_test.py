"""Small concurrent load test against a running server.

Usage: python scripts/load_test.py http://127.0.0.1:8000 --concurrency 100 --requests 2000

Exits non-zero if any request fails, so CI catches regressions such as the
connection pool deadlock this was written for (every request then hangs until
the timeout). Failures are listed by kind (status code or exception, path,
time), so a red run says what went wrong. The 30 s timeout is for a single
request: one uvicorn process with 100 connections on a CI runner has a tail of
several seconds (one request in 2000 once passed 15 s).
"""

import argparse
import asyncio
import collections
import sys
import time

import httpx

PATHS = ["/", "/yazi/stresle-basa-cikmanin-yollari", "/api/articles", "/api/articles/stresle-basa-cikmanin-yollari"]


async def run(base: str, concurrency: int, total: int) -> int:
    latencies: list[float] = []
    failures: collections.Counter[str] = collections.Counter()
    examples: list[str] = []
    sem = asyncio.Semaphore(concurrency)
    limits = httpx.Limits(max_connections=concurrency)
    async with httpx.AsyncClient(base_url=base, limits=limits, timeout=30, trust_env=False) as client:
        started = time.perf_counter()

        async def one(i: int) -> None:
            path = PATHS[i % len(PATHS)]
            async with sem:
                start = time.perf_counter()
                try:
                    res = await client.get(path)
                    if res.status_code >= 400:
                        kind = f"HTTP {res.status_code}"
                        failures[kind] += 1
                        examples.append(f"{kind} {path} at {start - started:.1f}s: {res.text[:200]}")
                except httpx.HTTPError as exc:
                    kind = type(exc).__name__
                    failures[kind] += 1
                    examples.append(
                        f"{kind} {path} at {start - started:.1f}s after {time.perf_counter() - start:.1f}s: {exc!r}"
                    )
                latencies.append(time.perf_counter() - start)

        await asyncio.gather(*(one(i) for i in range(total)))
        elapsed = time.perf_counter() - started

    latencies.sort()
    p50 = latencies[len(latencies) // 2] * 1000
    p95 = latencies[int(len(latencies) * 0.95)] * 1000
    errors = sum(failures.values())
    print(
        f"concurrency={concurrency} requests={total} rps={total / elapsed:.0f} "
        f"p50={p50:.0f}ms p95={p95:.0f}ms max={latencies[-1] * 1000:.0f}ms errors={errors}"
    )
    for kind, count in failures.most_common():
        print(f"  {count} x {kind}")
    for line in examples[:10]:
        print(f"  {line}")
    return errors


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("base_url")
    parser.add_argument("--concurrency", type=int, default=100)
    parser.add_argument("--requests", type=int, default=2000)
    args = parser.parse_args()
    errors = asyncio.run(run(args.base_url, args.concurrency, args.requests))
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
