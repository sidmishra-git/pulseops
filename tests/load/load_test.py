"""A small load test: how fast are the dashboard APIs, and how fast do workers run checks?

With Docker running (docker compose up):

    docker compose run --rm --build tests python tests/load/load_test.py \
        --base-url http://api:8000 --target-url http://demo-target:9000/

It creates its own account and monitors, measures, and deletes the monitors again.
Run it only against your own installation, never against someone else's server.
"""

import argparse
import asyncio
import secrets
import time

import httpx


def percentile(sorted_values: list[float], fraction: float) -> float:
    return sorted_values[min(int(len(sorted_values) * fraction), len(sorted_values) - 1)]


class Client:
    def __init__(self, base_url: str):
        self.http = httpx.AsyncClient(base_url=base_url, timeout=30)

    async def call(self, method: str, path: str, **kwargs):
        headers = {"X-CSRF-Token": self.http.cookies.get("pulseops_csrf") or ""}
        response = await self.http.request(method, f"/api/v1{path}", headers=headers, **kwargs)
        response.raise_for_status()
        return response.json() if response.content else None


async def measure_api(client: Client, path: str, total: int, concurrency: int) -> None:
    latencies: list[float] = []
    errors = 0
    remaining = iter(range(total))

    async def worker():
        nonlocal errors
        for _ in remaining:
            started = time.perf_counter()
            try:
                await client.call("GET", path)
                latencies.append((time.perf_counter() - started) * 1000)
            except httpx.HTTPError:
                errors += 1

    started = time.perf_counter()
    await asyncio.gather(*(worker() for _ in range(concurrency)))
    elapsed = time.perf_counter() - started
    latencies.sort()
    print(
        f"GET {path:<28} {total / elapsed:7.0f} req/s   "
        f"p50 {percentile(latencies, 0.50):6.1f} ms   p95 {percentile(latencies, 0.95):6.1f} ms   "
        f"p99 {percentile(latencies, 0.99):6.1f} ms   errors {errors}"
    )


async def manual_checks(client: Client, monitor_id: str) -> int:
    page = await client.call("GET", f"/monitors/{monitor_id}/checks?limit=100")
    return sum(1 for check in page["items"] if check["is_manual"])


async def measure_workers(client: Client, monitor_ids: list[str], rounds: int) -> None:
    jobs = len(monitor_ids) * rounds
    started = time.perf_counter()
    for _ in range(rounds):
        await asyncio.gather(*(client.call("POST", f"/monitors/{i}/check") for i in monitor_ids))
    waiting = set(monitor_ids)
    while waiting:
        if time.perf_counter() - started > 120:
            raise SystemExit("Gave up after 120 s. Is the worker running?")
        for monitor_id in list(waiting):
            if await manual_checks(client, monitor_id) >= rounds:
                waiting.remove(monitor_id)
        await asyncio.sleep(0.2)
    elapsed = time.perf_counter() - started
    print(f"Workers: {jobs} checks queued and saved in {elapsed:.1f} s = {jobs / elapsed:.0f}/s")


async def main(args: argparse.Namespace) -> None:
    client = Client(args.base_url)
    email = f"load-{secrets.token_hex(4)}@example.com"
    password = secrets.token_urlsafe(16)
    await client.call(
        "POST", "/auth/register", json={"email": email, "name": "Load", "password": password}
    )
    await client.call("POST", "/auth/login", json={"email": email, "password": password})
    org = await client.call("POST", "/organizations", json={"name": "Load test"})

    monitor_ids = []
    for number in range(args.monitors):
        monitor = await client.call(
            "POST",
            "/monitors",
            json={
                "organization_id": org["id"],
                "name": f"load-{number}",
                "url": args.target_url,
                "interval_sec": 3600,
                "timeout_sec": 5,
            },
        )
        monitor_ids.append(monitor["id"])
    await asyncio.sleep(5)  # let the first scheduled checks finish

    print(f"{args.monitors} monitors, {args.requests} requests each, {args.concurrency} at once")
    for path in ("/monitors", "/incidents", "/analytics/overview"):
        await measure_api(client, path, args.requests, args.concurrency)
    await measure_workers(client, monitor_ids, rounds=4)

    for monitor_id in monitor_ids:
        await client.call("DELETE", f"/monitors/{monitor_id}")
    await client.http.aclose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--target-url", required=True, help="what the test monitors check")
    parser.add_argument("--monitors", type=int, default=50)
    parser.add_argument("--requests", type=int, default=1000)
    parser.add_argument("--concurrency", type=int, default=20)
    asyncio.run(main(parser.parse_args()))
