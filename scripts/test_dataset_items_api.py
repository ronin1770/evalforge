"""Exercise the P2-03 API against a running EvalForge server."""

import json
import os
import secrets
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BASE = os.getenv("EVALFORGE_API_URL", "http://127.0.0.1:8000").rstrip("/")
API = BASE + "/api/v1"
token = None


def request(method, path, body=None, expected=200):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = json.dumps(body).encode() if body is not None else None
    req = Request(API + path, data=data, headers=headers, method=method)
    try:
        with urlopen(req, timeout=15) as response:
            status = response.status
            raw = response.read()
    except HTTPError as exc:
        status = exc.code
        raw = exc.read()
    except URLError as exc:
        raise SystemExit(f"Cannot reach {BASE}: {exc.reason}") from exc
    result = json.loads(raw) if raw else None
    if status != expected:
        raise AssertionError(
            f"{method} {path}: expected {expected}, got {status}: {result}"
        )
    return result


def check(number, description, condition=True):
    if not condition:
        raise AssertionError(f"Step {number} failed: {description}")
    print(f"PASS {number:02d}: {description}")


def main():
    global token
    suffix = secrets.token_hex(6)
    email = f"p203-{suffix}@example.test"
    password = "P203!" + secrets.token_urlsafe(24)
    request("POST", "/auth/register", {"email": email, "password": password}, 201)
    token = request("POST", "/auth/login", {"email": email, "password": password})[
        "access_token"
    ]

    tenant = request(
        "POST", "/tenants", {"name": "P2-03 API test", "slug": f"p203-{suffix}"}, 201
    )
    tenant_id = tenant["id"]
    check(1, "create tenant", tenant["slug"] == f"p203-{suffix}")

    datasets = f"/tenants/{tenant_id}/datasets"
    dataset = request("POST", datasets, {"name": "Item API test"}, 201)
    dataset_id = dataset["id"]
    check(2, "create dataset", dataset["status"] == "active")

    items = f"{datasets}/{dataset_id}/items"
    item = request(
        "POST",
        items,
        {
            "prompt": "Find the SQL injection",
            "context": "Review this query",
            "reference_response": "Use parameters",
            "metadata": {"category": "security"},
        },
        201,
    )
    item_id = item["id"]
    check(
        3,
        "create item",
        item["ordinal"] == 0 and item["metadata"] == {"category": "security"},
    )

    listed = request(
        "GET", items + "?" + urlencode({"prompt": "SQL", "limit": 10, "offset": 0})
    )
    check(4, "search and list items", len(listed) == 1 and listed[0]["id"] == item_id)

    item_path = f"{items}/{item_id}"
    found = request("GET", item_path)
    check(5, "retrieve item", found["prompt"] == "Find the SQL injection")

    updated = request("PATCH", item_path, {"context": None, "metadata": {}})
    check(
        6,
        "partially update item",
        updated["context"] is None and updated["metadata"] == {},
    )

    archived = request("POST", f"{datasets}/{dataset_id}/archive")
    check(7, "archive dataset", archived["status"] == "archived")

    request("POST", items, {"prompt": "Blocked"}, 409)
    check(8, "reject item creation on archived dataset")

    restored = request("POST", f"{datasets}/{dataset_id}/restore")
    check(9, "restore dataset", restored["status"] == "active")

    request("DELETE", item_path, expected=204)
    check(10, "delete item")

    request("GET", item_path, expected=404)
    check(11, "deleted item is no longer retrievable")
    print(f"All 11 API checks passed. Test tenant: {tenant_id}")


if __name__ == "__main__":
    try:
        main()
    except (AssertionError, KeyError, TypeError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        sys.exit(1)
