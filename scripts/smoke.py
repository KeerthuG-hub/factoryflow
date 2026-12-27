#!/usr/bin/env python3
"""Checks a running stack through the gateway. Standard library only.

  smoke.py http://localhost:8080                  full workflow test (creates data; CI only)
  smoke.py https://... --health [name=version]    read-only; waits for the given versions to be live
"""
import argparse
import json
import sys
import time
import urllib.request

SERVICES = ["product", "inventory", "machine", "quality", "scheduling", "production"]


def request(url, body=None, method=None, parse=json.load):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None,
                                 headers={"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(req, timeout=120) as res:
        return parse(res)


def running_version(base, name):
    if name == "frontend":
        return request(f"{base}/version", parse=lambda r: r.read().decode())
    health = request(f"{base}/api/{name}/health")
    assert health["status"] == "ok"
    return health["version"]


def check_health(base, expected, wait):
    pending = ["frontend", *SERVICES]
    deadline = time.time() + wait
    while pending:
        for name in list(pending):
            try:
                version = running_version(base, name)
                if expected.get(name, version) == version:
                    print(f"ok   {name} {version}", flush=True)
                    pending.remove(name)
            except (OSError, ValueError, KeyError, AssertionError) as e:
                print(f"wait {name}: {e}", flush=True)
        if pending:
            if time.time() > deadline:
                sys.exit(f"FAIL not healthy on the expected version: {', '.join(pending)}")
            time.sleep(10)


def check_workflow(base):
    api = f"{base}/api/production"
    order = request(f"{api}/orders", {"product_id": "bracket", "quantity": 4})
    url = f"{api}/orders/{order['id']}/advance"
    for force in (None, None, "fail"):  # start, finish, fail the first inspection
        order = request(url + (f"?force={force}" if force else ""), method="POST")
    assert order["attempt"] == 1 and order["pending_units"] == 2, f"rework not triggered: {order}"
    for _ in range(30):
        if order["status"] == "COMPLETED":
            break
        order = request(url + "?force=pass", method="POST")
    assert order["status"] == "COMPLETED" and order["good_units"] == 4, f"not completed: {order}"
    print(f"ok   workflow: {order['id']} reworked once and completed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("base")
    parser.add_argument("versions", nargs="*", help="name=version pairs that must be live")
    parser.add_argument("--health", action="store_true")
    parser.add_argument("--wait", type=int, default=120)
    args = parser.parse_intermixed_args()
    base = args.base.rstrip("/")
    check_health(base, dict(v.split("=", 1) for v in args.versions), args.wait)
    if not args.health:
        check_workflow(base)
