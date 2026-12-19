# ruff: noqa: E501
"""Evaluation authorization, blind projection, and lifecycle contracts."""

import asyncio
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.api.v1.evaluations import Criterion, Score, blind_detail, validate_scores
from app.core.exceptions import ApplicationError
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
        "/evaluation-queue/tasks",
        "/evaluation-history",
    ):
        assert prefix + path in paths
        assert (
            client.get((prefix + path).replace("{tenant_id}", str(uuid4()))).status_code
            == 401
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


def test_database_lifecycle_and_identity_denial(client, evaluation_db_fixture):  # noqa: F811
    engine, _, prefix, user = evaluation_db_fixture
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
        assignment = client.post(
            f"{base}/evaluation-assignments",
            headers=owner,
            json={
                "run_id": str(run),
                "rubric_version_id": version,
                "items": [
                    {"response_id": str(response_id), "reviewer_id": str(reviewer_id)},
                    {"response_id": str(response_id2), "reviewer_id": str(reviewer_id)},
                ],
            },
        )
        assert assignment.status_code == 201, assignment.text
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
                    "expected_revision": 0,
                },
            )
        )
        assert draft.status_code == 200, draft.text
        assert (
            client.get(
                f"{base}/evaluation-queue/tasks/{task_id}", headers=reviewer
            ).json()["neutral_label"]
            == "Response A"
        )
        payload = {
            "criteria": [{"criterion_key": "accuracy", "value": 5}],
            "expected_revision": 1,
        }
        submitted = client.post(
            f"{base}/evaluation-queue/tasks/{task_id}/submissions",
            headers={**reviewer, "Idempotency-Key": "first"},
            json=payload,
        )
        assert submitted.status_code == 201, submitted.text
        replay = client.post(
            f"{base}/evaluation-queue/tasks/{task_id}/submissions",
            headers={**reviewer, "Idempotency-Key": "first"},
            json=payload,
        )
        assert replay.json() == submitted.json()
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
