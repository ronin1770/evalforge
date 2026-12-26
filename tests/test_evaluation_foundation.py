# ruff: noqa: E501
"""Evaluation authorization, blind projection, and lifecycle contracts."""

import asyncio
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.api.v1.evaluations import (
    AssignmentCreate,
    Criterion,
    DraftWrite,
    Score,
    SubmissionWrite,
    assignment_request_hash,
    blind_detail,
    canonical_definition,
    stored_scores,
    validate_scores,
)
from app.core.exceptions import ApplicationError
from app.db.models import AuditLog
from app.db.models.epic2 import (
    Dataset,
    Experiment,
    ExperimentRun,
    ExperimentRunItem,
    ExperimentRunModel,
    ModelResponse,
)
from app.db.models.evaluation import (
    EvaluationAssignment,
    EvaluationDraft,
    EvaluationSubmission,
    EvaluationTask,
    Rubric,
    RubricVersion,
)
from tests.test_tenant_api import tenant_db as evaluation_db_fixture  # noqa: F401


def test_evaluation_routes_require_auth(client):
    paths = client.get("/openapi.json").json()["paths"]
    prefix = "/api/v1/tenants/{tenant_id}"
    for path in (
        "/rubrics",
        "/evaluation-assignments",
        "/evaluation-eligible-responses",
        "/evaluation-progress",
        "/evaluation-queue/tasks",
        "/evaluation-history",
    ):
        assert prefix + path in paths
        assert (
            client.get((prefix + path).replace("{tenant_id}", str(uuid4()))).status_code
            == 401
        )


def test_assignment_requires_single_reviewer():
    with pytest.raises(ValueError):
        AssignmentCreate.model_validate(
            {
                "run_id": str(uuid4()),
                "rubric_version_id": str(uuid4()),
                "items": [
                    {"response_id": str(uuid4()), "reviewer_id": str(uuid4())},
                    {"response_id": str(uuid4()), "reviewer_id": str(uuid4())},
                ],
            }
        )


def test_assignment_replay_hash_uses_canonical_items():
    run_id, version_id, reviewer_id, first, second = (uuid4() for _ in range(5))
    body = {
        "run_id": run_id,
        "rubric_version_id": version_id,
        "items": [
            {"response_id": first, "reviewer_id": reviewer_id},
            {"response_id": second, "reviewer_id": reviewer_id},
        ],
    }
    original = AssignmentCreate.model_validate(body)
    reordered = AssignmentCreate.model_validate(
        {**body, "items": list(reversed(body["items"]))}
    )
    changed = AssignmentCreate.model_validate({**body, "items": body["items"][:1]})
    assert assignment_request_hash(original) == assignment_request_hash(reordered)
    assert assignment_request_hash(original) != assignment_request_hash(changed)


def test_cookie_mutation_rejects_invalid_origin(client, monkeypatch):
    from types import SimpleNamespace

    import app.api.v1.evaluations as evaluations

    monkeypatch.setattr(
        evaluations,
        "current_web_user",
        lambda session, raw: SimpleNamespace(id=uuid4()),
    )
    response = client.post(
        f"/api/v1/tenants/{uuid4()}/evaluation-assignments",
        headers={
            "Cookie": "__Host-evalforge_session=opaque",
            "Origin": "https://evil.example",
        },
        json={
            "run_id": str(uuid4()),
            "rubric_version_id": str(uuid4()),
            "items": [{"response_id": str(uuid4()), "reviewer_id": str(uuid4())}],
        },
    )
    assert response.status_code == 403


def test_cookie_and_bearer_share_evaluation_principal(monkeypatch):
    from types import SimpleNamespace

    import pytest
    from starlette.requests import Request

    import app.api.v1.evaluations as evaluations
    from app.auth.csrf import csrf_token
    from app.core.config import Settings

    settings = Settings(environment="testing", debug=False)
    principal = SimpleNamespace(id=uuid4())
    monkeypatch.setattr(evaluations, "current_web_user", lambda session, raw: principal)

    async def bearer(session, settings, authorization):
        assert authorization == "Bearer token"
        return principal

    monkeypatch.setattr(evaluations, "get_current_user", bearer)

    def request(method, headers):
        return Request(
            {
                "type": "http",
                "method": method,
                "path": "/",
                "headers": [
                    (key.lower().encode(), value.encode())
                    for key, value in headers.items()
                ],
            }
        )

    with pytest.raises(evaluations.ApplicationError) as missing:
        asyncio.run(
            evaluations.evaluation_user(
                request("POST", {"origin": settings.frontend_public_origin}),
                None,
                settings,
                "opaque",
            )
        )
    assert missing.value.status_code == 403

    with pytest.raises(evaluations.ApplicationError) as cross_session:
        asyncio.run(
            evaluations.evaluation_user(
                request(
                    "POST",
                    {
                        "origin": settings.frontend_public_origin,
                        "x-csrf-token": csrf_token("another-session", settings),
                    },
                ),
                None,
                settings,
                "opaque",
            )
        )
    assert cross_session.value.status_code == 403

    assert (
        asyncio.run(
            evaluations.evaluation_user(
                request(
                    "POST",
                    {
                        "origin": settings.frontend_public_origin,
                        "x-csrf-token": csrf_token("opaque", settings),
                    },
                ),
                None,
                settings,
                "opaque",
            )
        )
        is principal
    )
    assert (
        asyncio.run(
            evaluations.evaluation_user(
                request("POST", {"authorization": "Bearer token"}),
                None,
                settings,
                None,
            )
        )
        is principal
    )


def test_blind_projection_omits_structured_identity():
    from datetime import datetime, timezone
    from types import SimpleNamespace

    task = SimpleNamespace(
        id=uuid4(),
        assignment_id=uuid4(),
        neutral_label="Response A",
        state="pending",
        created_at=datetime.now(timezone.utc),
        presentation_ordinal=1,
        prompt="Prompt",
        context=None,
        response_text="Original response",
        revision=1,
        response_id=uuid4(),
        model_name="secret-model",
        provider_name="secret-provider",
    )
    version = SimpleNamespace(id=uuid4(), name="Quality", version=1, criteria=[])
    result = blind_detail(task, version)
    assert result["neutral_label"] == "Response A"
    assert result["response_text"] == "Original response"
    assert all(
        key not in str(result).lower()
        for key in (
            "response_id",
            "model_name",
            "provider_name",
            "secret-model",
            "secret-provider",
        )
    )


def test_score_validation_rejects_out_of_scale():
    from types import SimpleNamespace

    criterion = Criterion(
        key="accuracy",
        label="Accuracy",
        kind="numeric",
        weight=100,
        scale={"min": 1, "max": 5, "step": 1},
    )
    version = SimpleNamespace(criteria=[criterion.model_dump()])
    validate_scores(version, [Score(criterion_key="accuracy", value=5)], final=True)
    try:
        validate_scores(version, [Score(criterion_key="accuracy", value=6)], final=True)
    except ApplicationError as error:
        assert error.status_code == 422
    else:
        raise AssertionError("out-of-scale score was accepted")


def test_revision_contract_separates_draft_and_task():
    from pydantic import ValidationError

    assert (
        DraftWrite(criteria=[], expected_draft_revision=0).expected_draft_revision == 0
    )
    assert (
        SubmissionWrite(
            criteria=[], expected_draft_revision=2, expected_task_revision=1
        ).expected_task_revision
        == 1
    )
    with pytest.raises(ValidationError):
        DraftWrite.model_validate({"criteria": [], "expected_revision": 0})
    with pytest.raises(ValidationError):
        SubmissionWrite.model_validate({"criteria": [], "expected_draft_revision": 2})


def test_final_score_validation_rejects_missing_duplicate_and_unknown():
    from types import SimpleNamespace

    criteria = [
        Criterion(
            key="accuracy",
            label="Accuracy",
            kind="numeric",
            weight=50,
            scale={"min": 1, "max": 5, "step": 1},
        ),
        Criterion(
            key="quality",
            label="Quality",
            kind="pass_fail",
            weight=50,
            require_rationale=True,
        ),
    ]
    version = SimpleNamespace(criteria=[c.model_dump() for c in criteria])
    score = Score(criterion_key="accuracy", value=5)
    validate_scores(version, [score], final=False)
    for scores in (
        [score],
        [score, score],
        [Score(criterion_key="unknown", value=5)],
        [score, Score(criterion_key="quality", value="pass")],
    ):
        with pytest.raises(ApplicationError):
            validate_scores(version, scores, final=True)
    with pytest.raises(ValueError):
        Score(criterion_key="quality", value="invalid")
    validate_scores(
        version,
        [score, Score(criterion_key="quality", value="pass", rationale="Checked")],
        final=True,
    )


def test_labeled_score_uses_published_mapping():
    from types import SimpleNamespace

    criterion = Criterion(
        key="quality",
        label="Quality",
        kind="labeled",
        weight=100,
        options=[
            {"id": "poor", "label": "Poor", "value": 0},
            {"id": "excellent", "label": "Excellent", "value": 5},
        ],
    )
    version = SimpleNamespace(criteria=[criterion.model_dump()])
    selection = Score(criterion_key="quality", selected_option_id="excellent")
    validate_scores(version, [selection], final=True)
    assert stored_scores(version, [selection])[0]["numeric_value"] == 5
    with pytest.raises(ApplicationError):
        validate_scores(
            version,
            [
                Score(
                    criterion_key="quality",
                    selected_option_id="excellent",
                    numeric_value=9,
                )
            ],
            final=True,
        )
    with pytest.raises(ApplicationError):
        validate_scores(
            version,
            [Score(criterion_key="quality", selected_option_id="missing")],
            final=True,
        )


def test_definition_hash_ignores_json_key_order():
    assert canonical_definition([{"key": "a", "weight": 100}]) == canonical_definition(
        [{"weight": 100, "key": "a"}]
    )


def test_database_lifecycle_and_identity_denial(client, evaluation_db_fixture):  # noqa: F811
    engine, runtime_sessions, prefix, user = evaluation_db_fixture
    owner_id, owner = user()
    reviewer_id, reviewer = user()
    viewer_id, viewer = user()
    other_reviewer_id, other_reviewer = user()
    tenant = client.post(
        "/api/v1/tenants",
        headers=owner,
        json={"name": "Evaluation", "slug": prefix + "-evaluation"},
    ).json()["id"]
    tenant = UUID(tenant)
    base = f"/api/v1/tenants/{tenant}"
    membership_ids = {}
    for uid, role in (
        (reviewer_id, "evaluator"),
        (viewer_id, "viewer"),
        (other_reviewer_id, "evaluator"),
    ):
        response = client.post(
            f"{base}/memberships",
            headers=owner,
            json={"user_id": str(uid), "role": role},
        )
        assert response.status_code == 201, response.text
        membership_ids[uid] = response.json()["id"]
    (
        dataset,
        experiment,
        run,
        run_item,
        run_model,
        response_id,
        run_model2,
        response_id2,
    ) = (uuid4() for _ in range(8))
    with Session(engine) as session:
        session.add(Dataset(id=dataset, tenant_id=tenant, name="Source"))
        session.flush()
        session.add(
            Experiment(
                id=experiment, tenant_id=tenant, dataset_id=dataset, name="Experiment"
            )
        )
        session.flush()
        session.add(
            ExperimentRun(
                id=run,
                tenant_id=tenant,
                experiment_id=experiment,
                execution_version=1,
                status="completed",
                total_combinations=2,
                completed_combinations=2,
                successful_combinations=2,
                failed_combinations=0,
            )
        )
        session.flush()
        session.add(
            ExperimentRunItem(
                id=run_item,
                tenant_id=tenant,
                experiment_run_id=run,
                dataset_item_id=uuid4(),
                ordinal=0,
                prompt="Prompt",
            )
        )
        session.add(
            ExperimentRunModel(
                id=run_model,
                tenant_id=tenant,
                experiment_run_id=run,
                experiment_model_id=uuid4(),
                provider_name="Hidden provider",
                model_name="Hidden model",
            )
        )
        session.add(
            ExperimentRunModel(
                id=run_model2,
                tenant_id=tenant,
                experiment_run_id=run,
                experiment_model_id=uuid4(),
                provider_name="Hidden provider 2",
                model_name="Hidden model 2",
            )
        )
        session.flush()
        session.add(
            ModelResponse(
                id=response_id,
                tenant_id=tenant,
                experiment_run_id=run,
                experiment_run_item_id=run_item,
                experiment_run_model_id=run_model,
                status="completed",
                response_text="Original response",
            )
        )
        session.add(
            ModelResponse(
                id=response_id2,
                tenant_id=tenant,
                experiment_run_id=run,
                experiment_run_item_id=run_item,
                experiment_run_model_id=run_model2,
                status="completed",
                response_text="Second original response",
            )
        )
        session.commit()
    try:
        rubric = client.post(f"{base}/rubrics", headers=owner, json={"name": "Quality"})
        assert rubric.status_code == 201, rubric.text
        rubric_id = rubric.json()["id"]
        patched = asyncio.run(
            client._request(
                "PATCH",
                f"{base}/rubrics/{rubric_id}",
                headers=owner,
                json={
                    "expected_revision": 1,
                    "criteria": [
                        {
                            "key": "accuracy",
                            "label": "Accuracy",
                            "kind": "numeric",
                            "weight": 100,
                            "scale": {"min": 1, "max": 5, "step": 1},
                        }
                    ],
                },
            )
        )
        assert patched.status_code == 200, patched.text
        published = client.post(
            f"{base}/rubrics/{rubric_id}/publish",
            headers=owner,
            json={"expected_revision": 2},
        )
        assert published.status_code == 201, published.text
        version = published.json()["id"]
        with Session(engine) as session:
            with pytest.raises(DBAPIError):
                session.execute(
                    update(RubricVersion)
                    .where(RubricVersion.id == UUID(version))
                    .values(name="Changed")
                )
            session.rollback()
        assignment_payload = {
            "run_id": str(run),
            "rubric_version_id": version,
            "items": [
                {"response_id": str(response_id), "reviewer_id": str(reviewer_id)},
                {"response_id": str(response_id2), "reviewer_id": str(reviewer_id)},
            ],
        }
        assignment = client.post(
            f"{base}/evaluation-assignments",
            headers={**owner, "Idempotency-Key": "assignment-first"},
            json=assignment_payload,
        )
        assert assignment.status_code == 201, assignment.text
        replay = client.post(
            f"{base}/evaluation-assignments",
            headers={**owner, "Idempotency-Key": "assignment-first"},
            json={
                **assignment_payload,
                "items": list(reversed(assignment_payload["items"])),
            },
        )
        assert replay.json() == assignment.json()
        conflict = client.post(
            f"{base}/evaluation-assignments",
            headers={**owner, "Idempotency-Key": "assignment-first"},
            json={**assignment_payload, "items": assignment_payload["items"][:1]},
        )
        assert conflict.status_code == 409
        assert conflict.json()["error"]["code"] == "idempotency_conflict"
        duplicate = client.post(
            f"{base}/evaluation-assignments",
            headers=owner,
            json={
                "run_id": str(run),
                "rubric_version_id": version,
                "items": [
                    {"response_id": str(response_id), "reviewer_id": str(reviewer_id)}
                ],
            },
        )
        assert duplicate.status_code == 409, duplicate.text
        queue = client.get(f"{base}/evaluation-queue/tasks", headers=reviewer)
        assert queue.status_code == 200, queue.text
        task_id = queue.json()["items"][0]["task_id"]
        labels = [item["neutral_label"] for item in queue.json()["items"]]
        assert labels == ["Response A", "Response B"]
        detail = client.get(
            f"{base}/evaluation-queue/tasks/{task_id}", headers=reviewer
        )
        assert detail.status_code == 200, detail.text
        assert detail.json()["position"] == 1 and detail.json()["total"] == 2
        assert "response_id" not in detail.text and "Hidden model" not in detail.text
        second_task = queue.json()["items"][1]
        assert all(item["submission_id"] is None for item in queue.json()["items"])
        moved = client.post(
            f"{base}/evaluation-assignments/{assignment.json()['id']}/tasks/{second_task['task_id']}/reassign",
            headers=owner,
            json={
                "reviewer_id": str(other_reviewer_id),
                "expected_revision": 1,
                "reason": "Coverage",
            },
        )
        assert moved.status_code == 200, moved.text
        assert moved.json()["id"] == second_task["task_id"]
        assert moved.json()["neutral_label"] == second_task["neutral_label"]
        assert moved.json()["assignment_id"] != assignment.json()["id"]
        assert (
            client.get(
                f"{base}/evaluation-queue/tasks/{second_task['task_id']}",
                headers=reviewer,
            ).status_code
            == 404
        )
        assert (
            client.get(
                f"{base}/evaluation-queue/tasks/{second_task['task_id']}",
                headers=other_reviewer,
            ).status_code
            == 200
        )
        assert (
            client.get(
                f"/api/v1/tenants/{uuid4()}/evaluation-queue/tasks/{task_id}",
                headers=reviewer,
            ).status_code
            == 404
        )
        assert (
            client.get(
                f"{base}/evaluation-queue/tasks/{task_id}", headers=viewer
            ).status_code
            == 403
        )
        assert (
            client.get(
                f"{base}/evaluation-queue/tasks/{task_id}", headers=other_reviewer
            ).status_code
            == 404
        )
        assert (
            client.get(f"{base}/experiments/{experiment}", headers=reviewer).status_code
            == 403
        )
        assert (
            client.get(
                f"{base}/experiments/{experiment}/runs/{run}/results", headers=reviewer
            ).status_code
            == 403
        )
        assert (
            client.get(
                f"{base}/experiments/{experiment}/runs/{run}/results", headers=viewer
            ).status_code
            == 200
        )
        draft = asyncio.run(
            client._request(
                "PUT",
                f"{base}/evaluation-queue/tasks/{task_id}/draft",
                headers=reviewer,
                json={
                    "criteria": [{"criterion_key": "accuracy", "value": 5}],
                    "expected_draft_revision": 0,
                },
            )
        )
        assert draft.status_code == 200, draft.text
        draft_queue = client.get(
            f"{base}/evaluation-queue/tasks?status=in_progress", headers=reviewer
        )
        assert draft_queue.status_code == 200, draft_queue.text
        assert draft_queue.json()["items"][0]["submission_id"] is None
        stale_draft = asyncio.run(
            client._request(
                "PUT",
                f"{base}/evaluation-queue/tasks/{task_id}/draft",
                headers=reviewer,
                json={"criteria": [], "expected_draft_revision": 0},
            )
        )
        assert stale_draft.status_code == 412
        assert (
            client.get(
                f"{base}/evaluation-queue/tasks/{task_id}", headers=reviewer
            ).json()["draft"]["revision"]
            == 1
        )
        updated_draft = asyncio.run(
            client._request(
                "PUT",
                f"{base}/evaluation-queue/tasks/{task_id}/draft",
                headers=reviewer,
                json={
                    "criteria": [{"criterion_key": "accuracy", "value": 5}],
                    "expected_draft_revision": 1,
                },
            )
        )
        assert updated_draft.status_code == 200, updated_draft.text
        assert updated_draft.json()["revision"] == 2
        assert (
            client.get(
                f"{base}/evaluation-queue/tasks/{task_id}", headers=reviewer
            ).json()["neutral_label"]
            == "Response A"
        )
        payload = {
            "criteria": [{"criterion_key": "accuracy", "value": 5}],
            "expected_draft_revision": 2,
            "expected_task_revision": 1,
        }
        stale_submit = client.post(
            f"{base}/evaluation-queue/tasks/{task_id}/submissions",
            headers={**reviewer, "Idempotency-Key": "stale"},
            json={**payload, "expected_draft_revision": 1},
        )
        assert stale_submit.status_code == 412
        stale_task = client.post(
            f"{base}/evaluation-queue/tasks/{task_id}/submissions",
            headers={**reviewer, "Idempotency-Key": "stale-task"},
            json={**payload, "expected_task_revision": 2},
        )
        assert stale_task.status_code == 412
        submitted = client.post(
            f"{base}/evaluation-queue/tasks/{task_id}/submissions",
            headers={**reviewer, "Idempotency-Key": "first"},
            json=payload,
        )
        assert submitted.status_code == 201, submitted.text
        submitted_queue = client.get(
            f"{base}/evaluation-queue/tasks?status=submitted", headers=reviewer
        )
        assert submitted_queue.status_code == 200, submitted_queue.text
        assert (
            submitted_queue.json()["items"][0]["submission_id"]
            == submitted.json()["submission_id"]
        )
        progress = client.get(f"{base}/evaluation-progress", headers=owner)
        assert progress.status_code == 200, progress.text
        assert progress.json()["total_tasks"] == 2
        assert progress.json()["submitted_tasks"] == 1
        rejected_reassign = client.post(
            f"{base}/evaluation-assignments/{assignment.json()['id']}/tasks/{task_id}/reassign",
            headers=owner,
            json={
                "reviewer_id": str(other_reviewer_id),
                "expected_revision": 2,
                "reason": "Late",
            },
        )
        assert rejected_reassign.status_code == 409
        assert rejected_reassign.json()["error"]["code"] == "already_submitted"
        replay = client.post(
            f"{base}/evaluation-queue/tasks/{task_id}/submissions",
            headers={**reviewer, "Idempotency-Key": "first"},
            json=payload,
        )
        assert replay.json() == submitted.json()
        with Session(engine) as session:
            assert (
                session.scalar(
                    select(func.count(AuditLog.id)).where(
                        AuditLog.tenant_id == tenant,
                        AuditLog.action == "evaluation.submit",
                        AuditLog.resource_id == UUID(submitted.json()["submission_id"]),
                    )
                )
                == 1
            )
        assert (
            client.post(
                f"{base}/evaluation-queue/tasks/{task_id}/submissions",
                headers={**reviewer, "Idempotency-Key": "first"},
                json={**payload, "feedback": "different"},
            ).status_code
            == 409
        )
        assert (
            client.post(
                f"{base}/evaluation-queue/tasks/{task_id}/submissions",
                headers={**reviewer, "Idempotency-Key": "other"},
                json=payload,
            ).status_code
            == 409
        )
        assert (
            asyncio.run(
                client._request(
                    "PUT",
                    f"{base}/evaluation-queue/tasks/{task_id}/draft",
                    headers=reviewer,
                    json={"criteria": [], "expected_draft_revision": 2},
                )
            ).status_code
            == 409
        )
        with Session(engine) as session:
            with pytest.raises(DBAPIError):
                session.execute(
                    update(EvaluationSubmission)
                    .where(
                        EvaluationSubmission.id
                        == UUID(submitted.json()["submission_id"])
                    )
                    .values(feedback="Changed")
                )
            session.rollback()
        history = client.get(
            f"{base}/evaluation-history/{submitted.json()['submission_id']}",
            headers=reviewer,
        )
        assert history.status_code == 200, history.text
        assert "response_id" not in history.text and "Hidden model" not in history.text
        # Simulate legacy metadata drift through the administrator connection.
        # The normal reassignment endpoint above must continue to reject it.
        with Session(engine) as session:
            session.execute(
                update(EvaluationTask)
                .where(EvaluationTask.id == UUID(task_id))
                .values(reviewer_id=other_reviewer_id)
            )
            session.commit()
        historical_list = client.get(f"{base}/evaluation-history", headers=reviewer)
        assert historical_list.status_code == 200, historical_list.text
        assert submitted.json()["submission_id"] in {
            item["submission_id"] for item in historical_list.json()["items"]
        }
        historical_detail = client.get(
            f"{base}/evaluation-history/{submitted.json()['submission_id']}",
            headers=reviewer,
        )
        assert historical_detail.status_code == 200, historical_detail.text
        assert (
            historical_detail.json()["rubric"]["version"]
            == history.json()["rubric"]["version"]
        )
        assert (
            historical_detail.json()["response_text"] == history.json()["response_text"]
        )
        assert (
            client.get(
                f"{base}/evaluation-queue/tasks/{task_id}", headers=reviewer
            ).status_code
            == 404
        )
        assert (
            client.get(f"{base}/evaluation-history", headers=other_reviewer).json()[
                "items"
            ]
            == []
        )
        assert (
            client.get(
                f"{base}/evaluation-history/{submitted.json()['submission_id']}",
                headers=other_reviewer,
            ).status_code
            == 404
        )
        assert (
            client.get(
                f"/api/v1/tenants/{uuid4()}/evaluation-history/{submitted.json()['submission_id']}",
                headers=reviewer,
            ).status_code
            == 404
        )
        with runtime_sessions() as session:
            from app.db.tenant_context import set_identity, set_tenant

            set_identity(session, reviewer_id)
            set_tenant(session, tenant)
            assert (
                session.scalar(
                    select(func.count())
                    .select_from(EvaluationTask)
                    .where(EvaluationTask.id == UUID(task_id))
                )
                == 0
            )
            assert (
                session.scalar(
                    select(
                        func.evalforge.historical_submission_context(
                            tenant, UUID(submitted.json()["submission_id"])
                        )
                    )
                )
                is not None
            )
            assert (
                session.scalar(
                    select(
                        func.evalforge.historical_submission_context(
                            uuid4(), UUID(submitted.json()["submission_id"])
                        )
                    )
                )
                is None
            )
        assert (
            client.get(
                f"{base}/evaluation-history/{submitted.json()['submission_id']}",
                headers=viewer,
            ).status_code
            == 403
        )
        suspended = asyncio.run(
            client._request(
                "PATCH",
                f"{base}/memberships/{membership_ids[reviewer_id]}",
                headers=owner,
                json={"status": "suspended"},
            )
        )
        assert suspended.status_code == 200, suspended.text
        assert (
            client.get(
                f"{base}/evaluation-history/{submitted.json()['submission_id']}",
                headers=reviewer,
            ).status_code
            == 404
        )
    finally:
        with Session(engine) as session:
            session.execute(
                text(
                    "ALTER TABLE evalforge.experiment_run_items DISABLE TRIGGER reject_mutation"
                )
            )
            session.execute(
                text(
                    "ALTER TABLE evalforge.experiment_run_models DISABLE TRIGGER reject_mutation"
                )
            )
            for model in (
                EvaluationSubmission,
                EvaluationDraft,
                EvaluationTask,
                EvaluationAssignment,
                RubricVersion,
                Rubric,
                ModelResponse,
                ExperimentRunModel,
                ExperimentRunItem,
                ExperimentRun,
                Experiment,
                Dataset,
            ):
                session.execute(delete(model).where(model.tenant_id == tenant))
            session.execute(
                text(
                    "ALTER TABLE evalforge.experiment_run_items ENABLE TRIGGER reject_mutation"
                )
            )
            session.execute(
                text(
                    "ALTER TABLE evalforge.experiment_run_models ENABLE TRIGGER reject_mutation"
                )
            )
            session.commit()
