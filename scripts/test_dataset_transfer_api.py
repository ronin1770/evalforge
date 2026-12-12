"""Run a P2-04 smoke test against a running EvalForge API."""

import csv
import io
import json
import os
import secrets

import httpx

BASE = os.getenv("EVALFORGE_API_URL", "http://127.0.0.1:8000").rstrip("/")


def expect(response: httpx.Response, status: int) -> httpx.Response:
    if response.status_code != status:
        raise AssertionError(
            f"{response.request.method} {response.request.url}: "
            f"expected {status}, got {response.status_code}: {response.text[:500]}"
        )
    return response


def main() -> None:
    suffix = secrets.token_hex(6)
    email = f"p204-{suffix}@example.test"
    password = "P204!" + secrets.token_urlsafe(24)
    with httpx.Client(base_url=BASE + "/api/v1", timeout=30) as client:
        try:
            expect(
                client.post(
                    "/auth/register", json={"email": email, "password": password}
                ),
                201,
            )
            token = expect(
                client.post("/auth/login", json={"email": email, "password": password}),
                200,
            ).json()["access_token"]
        except httpx.ConnectError as exc:
            raise SystemExit(f"Cannot reach {BASE}; start the API first.") from exc
        client.headers["Authorization"] = f"Bearer {token}"
        tenant = expect(
            client.post(
                "/tenants", json={"name": "P2-04 API test", "slug": f"p204-{suffix}"}
            ),
            201,
        ).json()
        datasets = f"/tenants/{tenant['id']}/datasets"
        dataset = expect(
            client.post(datasets, json={"name": "Transfer smoke test"}), 201
        ).json()
        path = f"{datasets}/{dataset['id']}"

        csv_data = (
            "prompt,context,reference_response\n"
            '"Hello, world","first\nsecond","answer"\n'
            '"=SUM(1,2)",,\n'
        )
        result = expect(
            client.post(
                path + "/import?format=csv",
                files={"file": ("items.csv", csv_data, "text/csv")},
            ),
            200,
        ).json()
        assert result["imported_records"] == 2, result
        print("PASS CSV import with comma, multiline value, null fields")

        json_data = [
            {"prompt": "Unicode café", "context": "", "reference_response": None}
        ]
        result = expect(
            client.post(
                path + "/import?format=json",
                files={
                    "file": (
                        "items.json",
                        json.dumps(json_data),
                        "application/json",
                    )
                },
            ),
            200,
        ).json()
        assert result["imported_records"] == 1, result
        exported = expect(client.get(path + "/export?format=json"), 200).json()
        assert len(exported) == 3 and exported[2] == json_data[0], exported
        assert all(
            set(item) == {"prompt", "context", "reference_response"}
            for item in exported
        )
        print("PASS JSON import/export preserves portable values")

        csv_export = expect(client.get(path + "/export?format=csv"), 200)
        rows = list(csv.DictReader(io.StringIO(csv_export.text)))
        assert rows[1]["prompt"] == "'=SUM(1,2)", rows
        print("PASS CSV export prefixes formula-like values")

        bad = b'[{"prompt":"valid"},{"prompt":" ","context":42}]'
        failure = expect(
            client.post(
                path + "/import?format=json",
                files={"file": ("bad.json", bad, "application/json")},
            ),
            422,
        ).json()
        assert failure["imported_records"] == 0 and failure["invalid_records"] == 1, (
            failure
        )
        assert len(expect(client.get(path + "/export?format=json"), 200).json()) == 3
        print("PASS invalid import leaves dataset unchanged")

        expect(client.post(path + "/archive"), 200)
        expect(
            client.post(
                path + "/import?format=json",
                files={
                    "file": (
                        "items.json",
                        b'[{"prompt":"blocked"}]',
                        "application/json",
                    )
                },
            ),
            409,
        )
        print("PASS archived dataset rejects import")
        print(
            "Smoke test passed. Created tenant "
            f"{tenant['id']} and dataset {dataset['id']}."
        )


if __name__ == "__main__":
    main()
