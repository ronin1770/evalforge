"""Portable transfer validation and CSV escaping."""

import csv
import io
import json

import pytest

from app.audit import record_event
from app.tenancy.dataset_transfer import FIELDS, csv_safe, parse_import


@pytest.mark.parametrize("trigger", list("=+-@＝＋－＠\t\r\n"))
@pytest.mark.parametrize("field", FIELDS)
def test_csv_direct_triggers(trigger, field):
    value = trigger + "content"
    row = {key: "ordinary" for key in FIELDS}
    row[field] = value
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=FIELDS)
    writer.writeheader()
    writer.writerow({key: csv_safe(row[key]) for key in FIELDS})
    assert list(csv.DictReader(io.StringIO(buffer.getvalue())))[0][field] == "'" + value
    assert json.loads(json.dumps(row))[field] == value


@pytest.mark.parametrize("prefix", [" ", "\u00a0", "\t", "\u200b", "\ufeff"])
@pytest.mark.parametrize("trigger", list("=+-@＝＋－＠"))
def test_csv_prefixed_formulas(prefix, trigger):
    assert csv_safe(prefix + trigger + "x") == "'" + prefix + trigger + "x"


@pytest.mark.parametrize(
    "value", ["ordinary", "", "'quoted", "x=y", "a,b", 'a"b', "a\nb"]
)
def test_csv_ordinary_values(value):
    assert csv_safe(value) == value


def test_parse_json_and_csv():
    records, failure = parse_import(
        json.dumps(
            [{"prompt": "Hi", "context": "", "reference_response": None}]
        ).encode(),
        "json",
        10,
    )
    assert failure is None
    assert records[0] == {"prompt": "Hi", "context": "", "reference_response": None}
    records, failure = parse_import(
        b'\xef\xbb\xbfprompt,context\n"Hello, world","multi\nline"\n', "csv", 10
    )
    assert failure is None
    assert records[0]["context"] == "multi\nline"
    assert records[0]["reference_response"] is None


def test_invalid_rows_and_headers():
    _, failure = parse_import(
        b'[{"prompt":" "},{"prompt":"ok","context":7}]', "json", 10
    )
    assert failure["invalid_records"] == 2
    assert [error["row"] for error in failure["errors"]] == [1, 2]
    _, failure = parse_import(b"prompt,prompt\na,b\n", "csv", 10)
    assert failure["status"] == "failed"


def test_audit_allowlist_rejects_unknown_metadata():
    with pytest.raises(ValueError):
        record_event(
            None,
            action="x",
            resource_type="dataset",
            status="success",
            metadata={"prompt": "secret"},
        )
    with pytest.raises(ValueError):
        record_event(
            None,
            action="x",
            resource_type="dataset",
            status="success",
            metadata={"exported_records": True},
        )


def test_request_limits(client):
    from uuid import uuid4

    tenant, dataset = uuid4(), uuid4()
    base = f"/api/v1/tenants/{tenant}/datasets/{dataset}"
    assert client.post(base + "/import", content=b"x" * 17000).status_code != 413
    assert (
        client.post(base + "/import", content=b"x" * (11 * 1024 * 1024)).status_code
        == 413
    )
    assert client.post(base, content=b"x" * 17000).status_code == 413


def test_streamed_body_limit_without_content_length():
    import asyncio

    from app.api.middleware import RequestBodyLimitMiddleware

    async def inner(scope, receive, send):
        await receive()

    middleware = RequestBodyLimitMiddleware(
        inner, max_bytes=4, import_bytes=8, api_prefix="/api/v1"
    )
    scope = {"type": "http", "method": "POST", "path": "/ordinary", "headers": []}
    messages = []

    async def receive():
        return {"type": "http.request", "body": b"12345", "more_body": False}

    async def send(message):
        messages.append(message)

    asyncio.run(middleware(scope, receive, send))
    assert messages[0]["status"] == 413


def test_csv_extra_column_error_is_clear():
    _, failure = parse_import(b"prompt,context\nvalid,ok,extra\n", "csv", 10)
    assert failure["invalid_records"] == 1
    assert failure["errors"] == [{"message": "CSV row has extra columns.", "row": 1}]
