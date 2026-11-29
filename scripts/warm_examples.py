"""
Bring every example into the cache by checking it once on the running
real service (scripts/demo.sh warm).

A cached example is checked as is (it fills the Sentinel-2 pictures and
Copernicus traces that a first check fetches). An example whose radar
passes are not cached costs processing units: it is listed with its
estimate and only checked with --confirm. Claims are named warm-<key>
and replaced on every run.

Usage:
    python scripts/warm_examples.py [--service URL] [--confirm]
"""

import sys
import time
import argparse

import httpx


def wait(client, job_id):
    while True:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["state"] in ("done", "failed"):
            return job
        time.sleep(1)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--service", default="http://127.0.0.1:8100")
    parser.add_argument("--confirm", action="store_true", help="also fetch uncached examples")
    args = parser.parse_args(argv)

    failed = 0
    with httpx.Client(base_url=args.service, timeout=120) as client:
        for item in client.get("/api/examples").json()["examples"]:
            place = {"lat": item["lat"], "lon": item["lon"], "date": item["claimed_date"]}
            estimate = client.get("/api/estimate", params=place).json()
            cost = (
                f"{estimate['passes_to_fetch']} passes, about {estimate['units_estimated']} units"
            )
            if estimate["needs_confirm"] and not args.confirm:
                print(f"{item['key']:<22} skipped: not cached ({cost}); run with --confirm")
                continue
            claim = {
                "claim_id": f"warm-{item['key']}",
                "label": item["label"],
                "pin": {"lat": item["lat"], "lon": item["lon"]},
                "claimed_date": item["claimed_date"],
                "confirm": True,
            }
            started = time.time()
            reply = client.post("/api/claims", json=claim)
            if reply.status_code != 202:
                print(f"{item['key']:<22} refused: {reply.status_code} {reply.json()['detail']}")
                failed += 1
                continue
            job = wait(client, reply.json()["job_id"])
            seconds = time.time() - started
            if job["state"] == "failed":
                print(f"{item['key']:<22} failed after {seconds:.0f} s: {job['error']}")
                failed += 1
                continue
            verdict = client.get(f"/api/results/{claim['claim_id']}").json()["verdict"]
            print(
                f"{item['key']:<22} {verdict:<15} {seconds:6.1f} s (expected {item['expected']})"
            )
        usage = client.get("/api/estimate", params=place).json()
        print(f"units used this month (this service's tally): {usage['units_used_month']}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
