<p align="center">
  <img src="logos/eval-forge-long.png" alt="EvalForge logo" width="650">
</p>

# EvalForge

**An open-source, human-first LLM evaluation framework built with Python.**

Evaluate, benchmark and compare AI-generated chat responses using structured human feedback, configurable evaluation rubrics and reproducible testing workflows.

![Status](https://img.shields.io/badge/status-early%20development-orange)
![Language](https://img.shields.io/badge/language-Python-blue)
![Evaluation](https://img.shields.io/badge/evaluation-human--first-teal)
![Architecture](https://img.shields.io/badge/architecture-multi--tenant-blueviolet)

> **Project status:** Early development. The architecture and roadmap below describe the intended implementation, not currently available functionality.

## Run the frontend locally

Install Node.js 24 and enable Corepack, then run from the repository root:

```bash
corepack enable
cd frontend
corepack pnpm install --frozen-lockfile
corepack pnpm dev
```

Open [http://localhost:3000](http://localhost:3000). The public pages are placeholders; authenticated tenant workspaces remain blocked until the backend membership endpoint and server-managed session are integrated. See the [frontend README](frontend/README.md) for checks and architecture details.

## Overview

EvalForge is an open-source AI evaluation harness focused on evaluating the quality, accuracy, reliability and consistency of large language model (LLM) responses.

The project starts with human evaluation to establish structured, human-reviewed benchmarks before introducing automated evaluation, semantic similarity and LLM-as-a-Judge techniques.

It is designed for AI engineers, researchers, software development teams and organizations building reliable AI applications.

## Objectives

- Evaluate and compare responses from multiple frontier AI models.
- Establish reusable, human-reviewed AI evaluation datasets.
- Support transparent and reproducible LLM benchmarking.
- Measure response quality and identify AI reliability gaps.
- Support collaborative evaluation across organizations and teams.
- Establish a foundation for future automated evaluation and AI reliability research.

## Planned Core Features

| Feature | Description |
| --- | --- |
| Human evaluation | Structured manual assessment of AI-generated responses. |
| Multi-model support | Provider-independent integration with frontier LLM APIs. |
| Multi-tenancy | Isolated organizational workspaces, configurations and evaluation data. |
| Team collaboration | Multiple team members, role-based permissions and evaluation assignments. |
| Blind evaluation | Hide model identities and randomize response order to reduce bias. |
| Custom evaluation rubrics | Configurable criteria, scoring definitions, weights and acceptance thresholds. |
| Multiple evaluators | Independent assessments, disagreement detection and reviewer adjudication. |
| Dataset management | Reusable prompts, conversation histories and optional reference answers. |
| Model benchmarking | Compare response quality, latency, token usage and estimated API costs. |
| Evaluation reporting | Traceable results, score distributions and model comparisons. |

## Human Evaluation

Human evaluation is the starting point of the project. Evaluators assess AI-generated responses against predefined criteria rather than relying exclusively on another AI model to determine response quality.

### Default evaluation dimensions

| Dimension | Description |
| --- | --- |
| Correctness | Factual, mathematical and technical accuracy. |
| Relevance | Alignment with the user's question or objective. |
| Completeness | Coverage of applicable requirements. |
| Instruction following | Compliance with explicit instructions and constraints. |
| Reasoning | Logical consistency and support for conclusions. |
| Clarity | Readability, structure and precision. |
| Context retention | Appropriate use of relevant conversation history. |
| Groundedness | Support for material claims and avoidance of fabrication. |

The proposed default scoring scale is 1–5, with separate options for non-applicable and unverifiable criteria. Rubrics will be configurable and versioned to preserve historical evaluation results.

Pointwise evaluation will be implemented first, followed by pairwise comparison. Multiple independent evaluations of the same response will be preserved to support agreement measurement and review.

## High-Level Architecture

```mermaid
flowchart TD
    U[Users and Web Interface] --> A[Authentication and Authorization]
    A --> T[Tenant Context and Access Control]
    T --> P[Projects and Team Management]
    P --> D[Datasets and Test Cases]
    P --> R[Versioned Evaluation Rubrics]
    D --> E[Evaluation Runner]
    E --> M[Model Adapters]
    M <--> F[External Frontier Model APIs]
    M --> S[Model Responses]
    S --> H[Human Evaluation Engine]
    R --> H
    P --> H
    H --> V[Independent Scores and Review]
    V --> B[Reporting and Benchmarking]
    P --> DB[(Tenant-Isolated PostgreSQL)]
    D --> DB
    R --> DB
    S --> DB
    V --> DB
    DB --> B
```

The proposed architecture uses a modular Python application and a shared PostgreSQL database with tenant-scoped authorization and row-level security. Each user may belong to multiple tenants, and each response may be independently evaluated by multiple team members.

## Target Model Providers

| Provider | Model family | Status |
| --- | --- | --- |
| OpenAI | GPT | Planned |
| Anthropic | Claude | Planned |
| Google | Gemini | Planned |
| Additional providers and local models | Extensible adapters | Future |

Model identifiers and execution parameters will be configurable. Access to commercial models will require appropriate API credentials and may incur provider charges.

## Proposed Technology Stack

| Layer | Technology |
| --- | --- |
| Language | Python |
| Backend | FastAPI |
| Database | PostgreSQL |
| ORM and migrations | SQLAlchemy, Alembic |
| Data validation | Pydantic |
| Web interface | Jinja2, HTMX |
| Model integration | Provider SDKs |
| Testing | Pytest |
| Deployment | Docker Compose |

## Development Roadmap

- [ ] Phase 1 — Multi-tenant foundation, authentication and team management
- [ ] Phase 2 — Dataset management, model adapters and response collection
- [ ] Phase 3 — Human evaluation, versioned rubrics and independent scoring
- [ ] Phase 4 — Reporting, evaluator agreement and human-reviewed benchmark datasets
- [ ] Phase 5 — Deterministic and semantic evaluation
- [ ] Phase 6 — LLM-as-a-Judge, judge calibration and human-versus-AI evaluation research

## Use Cases

- AI chatbot evaluation and quality assurance
- Frontier LLM benchmarking and model selection
- Multi-turn conversation evaluation
- Prompt testing and regression testing
- AI application reliability assessments
- Human feedback dataset creation
- Research into evaluator consistency and automated judge reliability

## Getting Started

The project is currently in its initial development phase. Follow the prerequisite
installation steps below to prepare the local development environment.

## Pre-requisite installation

> **Python version:** These instructions use Python 3.10.12. This does not meet the
> Python 3.12+ requirement currently stated in the Phase 0 issue; update either the
> local Python version or the issue requirement before considering Phase 0 complete.

Install Python virtual-environment support, pip and Git:

```bash
sudo apt update
sudo apt install -y python3.10-venv python3-pip git
```

Verify the installed Python and Git versions:

```bash
python3 --version
git --version
```

From the EvalForge repository root, create and activate a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Confirm that the active Python interpreter belongs to the virtual environment:

```bash
which python
python --version
```

The interpreter path should end in `.venv/bin/python`, and the version should be
Python 3.10.12. Upgrade the Python packaging tools:

```bash
python -m pip install --upgrade pip setuptools wheel
```

Create `requirements.txt` with the Phase 0 dependencies:

```bash
cat > requirements.txt <<'EOF'
fastapi
uvicorn[standard]

sqlalchemy
alembic
psycopg[binary]

pydantic
pydantic-settings

openai
anthropic

pytest
ruff
httpx
EOF
```

Install and validate the dependencies:

```bash
python -m pip install -r requirements.txt
python -m pip check
```

Verify the core imports and development tools:

```bash
python -c "import fastapi, sqlalchemy, pydantic, openai, anthropic; print('Core imports successful')"
pytest --version
ruff --version
uvicorn --version
```

When tests and application files are available, run the project checks:

```bash
pytest
ruff check .
```

Deactivate the environment when finished:

```bash
deactivate
```

Reactivate it when returning to the project:

```bash
source .venv/bin/activate
```

## Running the API

Create the local environment file and update its PostgreSQL connection values as
needed. The API does not connect to the database during startup in P1-01.

```bash
cp --no-clobber .env.example .env
```

Start the development server from the repository root:

```bash
sed -i "s|^JWT_SIGNING_KEY=$|JWT_SIGNING_KEY=$(openssl rand -base64 32)|" .env
uvicorn app.main:app --reload
```

The API intentionally refuses to start without a dedicated signing key containing
at least 32 bytes. Never commit the generated key.

The API documentation is available at `http://127.0.0.1:8000/docs`. Verify the
unversioned liveness endpoint with:

```bash
curl http://127.0.0.1:8000/health
```

Expected response:

```json
{"status":"ok","service":"EvalForge"}
```

Application endpoints will be mounted under `/api/v1`. The API does not create
database tables at startup.

Run the automated tests and code-quality checks:

```bash
pytest
ruff check .
python -m pip check
```

## PostgreSQL database setup and migrations

EvalForge targets PostgreSQL 17 and separates database ownership, provisioning,
migration and runtime access. Run the idempotent role setup as the PostgreSQL
administrator:

```bash
sudo -u postgres psql --file scripts/create_roles.sql
```

Assign local passwords interactively so they are not stored in shell history or
the repository:

```bash
sudo -u postgres psql
```

```sql
\password evalforge_provisioner
\password evalforge_migrator
\password evalforge_app
\q
```

Provision the database and `evalforge` schema with the provisioning login. This
command is safe to repeat and prompts for the provisioning password:

```bash
psql --host 127.0.0.1 \
  --username evalforge_provisioner \
  --dbname postgres \
  --set database_name=evalforge \
  --file scripts/init_database.sql \
  --password
```

If `.env` does not exist, copy the example without overwriting any existing local
configuration. Replace both `change-me` placeholders with the URL-encoded
passwords for their respective roles. Rerun `scripts/create_roles.sql` and
`scripts/init_database.sql` before upgrading an existing database so the P2-11
worker roles exist, then apply the migrations:

```bash
cp --no-clobber .env.example .env
alembic upgrade head
alembic current
```

The migrations create the EPIC 1 identity tables and the EPIC 2 dataset, provider,
experiment, run, snapshot and response tables in the `evalforge` schema. They seed
the global roles and the OpenAI, Anthropic and Google provider catalogue. The
catalogue is read-only to the application role. Inspect the resulting tables with:

```bash
psql --host 127.0.0.1 --username evalforge_migrator \
  --dbname evalforge --command '\dt evalforge.*' --password
```

### Experiment execution worker

For server-managed provider credentials, set `GEMINI_API_KEY` and
`GEMINI_MODEL`, `ANTHROPIC_API_KEY` and `ANTHROPIC_MODEL`, or
`OPENAI_API_KEY` and `OPENAI_MODEL` in both the API and worker process
environments. Use the deployment secret store for keys; never place real keys
in the repository or frontend environment. The worker resolves an environment
key when it executes a run, so rotate a key by updating both environments,
restarting or reloading both processes, and verifying a run. Stored provider
configurations continue to use their encrypted database credentials.

After applying migration `20261225_0017`, grant one tenant access with the
migrator login (no key is accepted by the command):

```bash
python -m scripts.provision_environment_provider TENANT_UUID google
python -m scripts.provision_environment_provider TENANT_UUID anthropic --max-output-tokens 1024
python -m scripts.provision_environment_provider TENANT_UUID openai
```

Repeat the command to refresh an environment-backed configuration's model.
Pass `--inactive` to disable it or `--active` to re-enable it; omitting either
flag preserves the status of an existing configuration.
Anthropic uses 1024 as the default `max_output_tokens` when the option is omitted.
The command remains available for operational recovery.

After migration `20261225_0018`, automatic provisioning is restricted to tenants
whose operator-controlled `environment_providers_enabled` flag is true. The flag
defaults to false for existing and new tenants and is absent from tenant APIs.
An authorized database operator can opt a tenant in using the migrator login:

```sql
BEGIN;
SET LOCAL ROLE evalforge_owner;
SELECT set_config('evalforge.tenant_id', 'TENANT_UUID', true);
UPDATE evalforge.tenants
SET environment_providers_enabled = true
WHERE id = 'TENANT_UUID';
COMMIT;
```

Run this explicit job once after migrations and provider settings are deployed,
and whenever provider model settings or tenant eligibility change:

```bash
python -m scripts.reconcile_environment_providers
```

The job needs `MIGRATION_DATABASE_URL` and the same provider key/model pairs as
the API and worker. It attempts eligible tenants independently, preserves
configuration IDs and inactive states, and can be rerun safely, including after
a failed deployment. A nonzero exit means at least one tenant failed; failures
are logged and audited without credentials. Tenant creation commits before any
eligible provider provisioning attempt, so a temporary provisioning failure does
not fail onboarding. The deployment runner should invoke the command as one
controlled job, not in each API process. The existing tenant-specific experiment
worker identity is still required before end-to-end execution; provision it using
the command below.
Existing experiment associations and run snapshots retain their copied model
name. To use a refreshed model, create a new experiment selecting that
configuration. Tenant users cannot edit or delete these operator-managed
configurations through the API. Provision the experiment worker identity for
the tenant as described below before executing runs.

P2-11 uses committed `pending` runs as its durable PostgreSQL queue. Before
applying migration `20261217_0011`, rerun `scripts/create_roles.sql` as the
PostgreSQL administrator and `scripts/init_database.sql` as the provisioner to
create the separate claim owner and worker login. Assign the `evalforge_worker`
password with `\password evalforge_worker`, then set `WORKER_DATABASE_URL` to
its PostgreSQL URL. The worker login cannot invoke the API role's broad table
privileges; a restricted function claims runs across tenants, and normal worker
queries use tenant-scoped RLS.

Provision an inactive service identity for each tenant before starting its runs:

```bash
python -m scripts.provision_experiment_worker TENANT_UUID
```

Repeat this command when a new tenant is created. The service account has no
interactive login. Then start one or more separately managed worker processes:

```bash
python -m app.experiment_worker
```

The worker polls every 2 seconds by default, maintains a 120-second lease,
allows 3 concurrent provider calls, retries a combination at most 3 total
times, and fails incomplete runs after 2 hours. Configure these values with
the `EXPERIMENT_*` variables in `.env.example`. On SIGTERM or SIGINT the worker
stops claiming new runs and drains its current run. If the process exits before
draining, in-flight work is replayed after lease expiry. Provider calls can be billed more than once
after a crash, while persisted terminal rows remain unique. Historical
version-1 runs remain readable and are never dispatched by this worker.
Executor latency is stored as integer milliseconds using Python's nearest-even
rounding, clamped to PostgreSQL's 32-bit integer limit.

P2-13 retry behavior uses at most `EXPERIMENT_MAX_ATTEMPTS` reservations per
combination. `EXPERIMENT_MAX_RETRY_DELAY_SECONDS` defaults to 30. Provider
`Retry-After` is a minimum wait: if it exceeds that cap or the remaining run
time, the worker stops retrying and records the safe terminal error while the
run is open. Backoff releases provider capacity. A response completed by the
run deadline may commit afterward only while the current lease and running
run still pass the locked write check. Worker and database clocks should be
synchronized; the run deadline comes from database `created_at` and provider
completion is measured on the worker host.

Worker logs use `event=run_reclaimed` when `claim_count > 1`,
`event=retry_scheduled`, `event=retry_resumed`, `event=retry_stopped`,
`event=outcome_rejected`, and `event=combination_finished`. Fields contain
tenant, run, item, model, attempt, safe error code, delay and duration in
milliseconds where relevant. `outcome_rejected` covers lease loss or run
closure without claiming which occurred. These logs are best effort across
crashes; persisted claim and attempt counts are authoritative. Provider
latency is separate from combination duration, which includes retries and
waiting. Logs contain no prompt, response text, or credential fields.
Run the disposable PostgreSQL reliability test with
`TENANT_TEST_ADMIN_DATABASE_URL` and `TENANT_TEST_WORKER_DATABASE_URL` set to
the migrated database's administrator and `evalforge_worker` login URLs.

Verify that the API login can connect but cannot create persistent tables:

```bash
python -m scripts.verify_database
```

To verify migration reversibility, provision a disposable database with
`scripts/init_database.sql`, point `MIGRATION_DATABASE_URL` and `DATABASE_URL` in
your local `.env` to that database, then run:

```bash
alembic upgrade head
alembic downgrade base
alembic upgrade head
```

Do not run the downgrade check against a database containing valuable data.
EPIC 1 and EPIC 2 tenant-owned tables use PostgreSQL row-level security (RLS).
The application sets `evalforge.user_id` and `evalforge.tenant_id` with
transaction-local `set_config` calls after authentication and tenant selection.
A missing context denies access to tenant rows. The application login must remain
`NOBYPASSRLS` and must not own tables. Existing application authorization and
query filters remain in place. Never use the migration login for isolation tests.

Provider credentials are encrypted in the application with Fernet authenticated
encryption before storage. Generate a key with:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Set `PROVIDER_CREDENTIAL_ENCRYPTION_KEY` in the deployment environment or a
locally protected `.env` file. Back up this key separately from database backups
and restrict access to both copies; losing it makes stored credentials unreadable.
The `key_version` column reserves a path for later rotation. Until rotation code
is implemented, keep the same key for all instances and do not replace it while
credentials encrypted with the old key remain.

Run disposable-database integration tests with `TENANT_TEST_DATABASE_URL` set to
the application-role URL and `TENANT_TEST_ADMIN_DATABASE_URL` set to a disposable
test setup role with full schema access. The database must be migrated to head
before running those tests.

## Tenant role-based access control

Each active tenant membership grants one role. A user can hold different roles
across tenants. The API resolves the current membership on each request, so role
changes and suspensions take effect with the same access token.

| Permission | Owner | Admin | Evaluator | Viewer |
| --- | --- | --- | --- | --- |
| Read active tenant metadata | Yes | Yes | Yes | Yes |
| Read inactive tenant metadata | Yes | | | |
| Update active tenant settings | Yes | Yes | | |
| Deactivate or reactivate a tenant | Yes | | | |
| Read the directory and manage non-owner memberships | Yes | Yes | | |
| Grant ownership or modify owner memberships | Yes | | | |
| Read experiments and results (future) | Yes | Yes | Yes | Yes |
| Manage experiments (future) | Yes | Yes | | |
| Perform evaluations (future) | Yes | Yes | Yes | |

An authenticated user can create a tenant and becomes its first owner. Membership
writes preserve the last active owner. Tenant routes return HTTP 401 when
authentication is missing or invalid, 403 when a visible tenant action is
forbidden, and 404 when the tenant or scoped resource is inaccessible or missing.

See [Tenant management](tenants-readme.md) for API examples and
`/docs` on the running application for the OpenAPI operations.

## Authentication

Authentication endpoints are available below `/api/v1/auth`:

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/register` | Create an active user with an email and password. |
| `POST` | `/login` | Exchange an email and password for a token pair. |
| `POST` | `/refresh` | Atomically rotate a refresh token. |
| `POST` | `/logout` | Revoke one refresh-token family. |
| `GET` | `/me` | Return the active authenticated user. |

Access tokens are HS256 JWTs sent as `Authorization: Bearer <token>` and expire
after 15 minutes by default. Opaque refresh tokens are returned in JSON, stored
only as SHA-256 digests, and belong to a seven-day absolute session by default.
Rotation never extends that deadline. Reusing a consumed refresh token revokes
that session family; independent logins remain valid. Logout is idempotent and
does not revoke already-issued access tokens, which remain usable until expiry
while the user is active.

Registration and login are limited per client IP, and login also has a normalized
email/IP-pair limit. Refresh and logout are limited per client IP. Counters are
stored in PostgreSQL so limits apply across application workers. Forwarded client
IP headers are ignored unless the direct peer is listed in `TRUSTED_PROXY_IPS`.
Configure lifetimes, concurrency and limits with the authentication variables in
`.env.example`.

Example registration:

```bash
curl --request POST http://127.0.0.1:8000/api/v1/auth/register \
  --header 'Content-Type: application/json' \
  --data '{"email":"user@example.com","password":"your-password"}'
```

Example login:

```bash
curl --request POST http://127.0.0.1:8000/api/v1/auth/login \
  --header 'Content-Type: application/json' \
  --data '{"email":"user@example.com","password":"your-password"}'
```

Passwords and raw tokens must never be written to logs. Token responses include
`Cache-Control: no-store`.

## Tenant management

P1-05 adds tenant workspaces with membership-scoped access and an Owner assigned
at creation. The tenant guide covers the API, lifecycle rules, and a two-tenant
isolation test. [Tenant management guide](tenants-readme.md)

The [membership management guide](membership-management.md) covers the
authorization flow and an end-to-end API walkthrough.

## Audit logging

Audit logging records authentication and administrative outcomes. See the
[audit logging guide](audit-logging.md) for a reproducible API walkthrough and
SQL checks.

## Security and Responsible Evaluation

Tenant data isolation, secure API credential handling and evaluation traceability are foundational design requirements. Private prompts, customer responses and evaluation datasets must not be published without authorization.

Human evaluations may contain bias and disagreement. Benchmark reports should disclose their methodology, sample size, rubric version, evaluator coverage and relevant limitations. Human-reviewed scores should not automatically be treated as objective ground truth.

## Contributing

Contributions, architectural feedback and discussions are welcome. Areas of interest include human evaluation methodologies, scoring rubrics, LLM integrations, benchmark datasets and AI reliability research.

Open a GitHub issue to propose a feature, report a problem or discuss an evaluation methodology before starting substantial changes.

## License

The intended license is MIT. A LICENSE file will be added to formalize the open-source licensing terms.

## About

Initiated by **Farhan Munir** as an open-source AI engineering and reliability research initiative associated with [FAMRO LLC](https://famro-llc.com/).

The project aims to advance practical AI evaluation, transparent LLM benchmarking and dependable production AI systems through open-source engineering and reproducible research.

## Dataset management

Datasets are managed under `/api/v1/tenants/{tenant_id}/datasets`. The tenant ID
is authorized against the caller's active membership. Owners and admins can
create, update, archive, restore, and delete datasets; evaluators and viewers
can read them. Create with `POST` and `{"name":"Benchmark","description":"Optional"}`.
`GET` supports `limit` (1–100), `offset`, `name` (case-insensitive substring),
and `status` (`active` or `archived`). Use `GET`, `PATCH`, or `DELETE` on
`/{dataset_id}`, and `POST` on `/{dataset_id}/archive` or `/{dataset_id}/restore`.
PATCH accepts `name` and `description`. Archived datasets remain readable but
cannot be edited. Names remain reserved while archived. Delete returns 409 if
an experiment references the dataset; deletion of an eligible dataset also
removes its dataset items. Each successful mutation records an audit event.
Run `alembic upgrade head` before using these endpoints. See the
[dataset testing guide](dataset-testing.md) for development database checks.

### Dataset items

Manage reusable text inputs at
`/api/v1/tenants/{tenant_id}/datasets/{dataset_id}/items`. Owners and admins
can create, update, and delete items; evaluators and viewers can read them.
`POST` accepts `prompt` (required, nonblank), optional `context` and
`reference_response`, and an optional JSON object `metadata` (default `{}`).
The server assigns each item's `id`, `ordinal`, tenant, dataset, and timestamps.
`GET` lists items in ordinal order with `limit` (1–100), `offset`, and optional
case-insensitive `prompt` substring search. `GET`, `PATCH`, and `DELETE` on
`/{item_id}` address one item. `PATCH` accepts only the four input fields;
`null` clears `context` or `reference_response`. Archived datasets remain
readable, but item mutations return 409. Deleting an item does not alter
historical experiment input snapshots. Successful mutations write audit events
without prompt or response text.

### Dataset import and export

`POST /api/v1/tenants/{tenant_id}/datasets/{dataset_id}/import` accepts a
multipart `file` containing UTF-8 CSV or JSON. Set `?format=csv` or `?format=json`,
or use a `.csv` or `.json` filename. CSV needs a `prompt` header and may include
`context` and `reference_response`; JSON is an array of objects with those same
fields. Prompts must be nonblank strings. Optional values may be strings or null.
Empty CSV optional cells import as null. Unknown fields, duplicate CSV headers,
malformed files, and empty imports return 422 with row errors where applicable.
The response includes `total_records`, `imported_records`, `invalid_records`,
`errors`, and `errors_truncated` on validation failure. Imports append all rows
atomically, permit duplicate prompts, and assign empty item metadata. Archived
datasets reject imports. The default limits are 10 MB per file and 10,000 records;
`MAX_DATASET_IMPORT_BYTES`, `MAX_DATASET_IMPORT_OVERHEAD_BYTES`, and
`MAX_DATASET_IMPORT_RECORDS` configure them. Oversized requests return 413.

`GET /api/v1/tenants/{tenant_id}/datasets/{dataset_id}/export?format=csv` (or
`format=json`) downloads the three portable fields in item ordinal order,
including for archived or empty datasets. JSON preserves their values exactly.
CSV is intended for spreadsheets and adds a leading ASCII apostrophe to fields
that begin with `=`, `+`, `-`, `@`, `＝`, `＋`, `－`, `＠`, TAB, CR, or LF. It also
adds an apostrophe when any of the eight formula characters follows leading
Unicode whitespace or control/format characters (`Cc` or `Cf`). CSV import
retains apostrophes. Spreadsheet behavior varies, so use JSON for lossless
transfer.

## Model adapter interface

`app.model_adapters` provides asynchronous, provider-independent contracts for
single-turn text generation. The common request includes a model identifier,
nonblank prompt, optional context and system instruction, generation settings,
and an optional deadline. Context is placed in one user message as
`Context:\n{context}\n\nPrompt:\n{prompt}`; a system instruction precedes it.
Dataset reference responses are evaluation data and are never included in the
model request automatically.

Callers must authorize tenant access to provider configurations and credentials
before creating an `AdapterRuntimeConfig`. Register a factory under the existing
`ModelProvider.name` (case and surrounding whitespace are normalized), resolve a
fresh adapter for each authorized configuration, then call `execute_generation`.
The executor applies the complete generation deadline and measures latency with
`time.perf_counter()` through provider response normalization. Its default
deadline is 60 seconds; `MODEL_ADAPTER_TIMEOUT_SECONDS` changes that setting.
External cancellation propagates. Provider timeouts and failures become safe,
typed `AdapterError` values; the interface does not retry automatically.

The deterministic mock needs no credentials or network access. Register it only
in tests or an explicit local development setup:

```python
import asyncio

from app.model_adapters import (
    AdapterRegistry, AdapterRuntimeConfig, MockAdapter, ModelRequest,
    execute_generation,
)

registry = AdapterRegistry()
registry.register("mock", lambda config: MockAdapter(response_text="Example"))
adapter = registry.resolve(AdapterRuntimeConfig(provider="mock"))
response = asyncio.run(execute_generation(adapter, ModelRequest(model="demo", prompt="Hello")))
print(response.response_text, response.latency_ms)
```

To add a provider, implement an adapter with a stable `provider` identifier and
`async generate(request) -> ModelResponse`, translate `build_messages(request)`
to the provider API without changing content or order, reject unsupported
requested settings, and normalize usage, finish reasons, and errors. Return the
response without latency; only `execute_generation` supplies `latency_ms`.
Implement `async count_tokens(request) -> TokenEstimate` for independent input
counting and `extract_token_usage(provider_response) -> TokenUsage` for generation
metadata. Call `execute_token_count(adapter, request)` only when a count is needed;
it applies the same deadline and safe error mapping as generation. Unsupported
counting returns `TokenEstimate(input_tokens=None, method="unavailable")`.
Counting and generation must use the same model and provider-bound messages.
The mock counts whitespace-separated message and response terms deterministically.
Its usage source is `simulated`; real adapters should mark provider metadata
`provider_reported`, explicit post-execution calculations `estimated`, and missing
metadata `unavailable`. Unknown counts remain `None`. Providers may derive total
only when their usage semantics support adding input and output. Cached input,
cache creation, and reasoning counts are breakdowns within those totals and must
not be added a second time. Generation never invokes counting automatically.
Keep provider SDK imports in provider adapter modules and register a factory
that returns a fresh adapter for the authorized tenant configuration. The
adapter must not persist experiments or own tenant authorization.

The existing `model_responses` table stores only input, output, and total token
counts. A subsequent persistence issue should add usage source and cached input,
cache creation, and reasoning breakdown fields, with nullable counts and a
mapping from the single `ModelResponse.usage` object. No schema change is part of
P2-05-01.

### OpenAI provider adapter (P2-06)

Install the pinned `openai==3.66.0` dependency from `requirements.txt`. Store an
OpenAI API key in a tenant-owned `ProviderConfiguration` using its encrypted
credential field. At the call boundary, use
`resolve_provider_configuration(session, user_id=..., tenant_id=...,
configuration_id=..., settings=...)`; it verifies active tenant membership and
the `PERFORM_EVALUATIONS` permission, fetches only that tenant's configuration,
decrypts the key, and returns `AdapterRuntimeConfig`. The resolver is independent
of provider SDKs. It has no global key fallback. Callers should use a request
scoped session with the usual user identity context.

Register the adapter with `register_openai(registry)` and resolve it using that
authorized runtime configuration. Invoke `execute_generation(adapter, request)`
for a stateless, non-streaming Responses API call, or
`execute_token_count(adapter, request)` for an independent native input token
count. Generation never calls the counting endpoint. Both operations use the
same model and provider-bound messages. The request model supports `temperature`
and `max_output_tokens`; unset values are omitted. Runtime provider settings are
currently unsupported and explicitly rejected. The adapter uses the official
OpenAI endpoint, sends `store=False`, disables SDK retries, and closes its async
client after each call. `store=False` does not guarantee zero provider retention.

Generation returns actual provider usage with source `provider_reported`, or
`unavailable` when usage is absent. Cached input and reasoning counts remain
breakdowns within total usage. The native count returns a `TokenEstimate` with
method `openai_native`; it is never substituted for actual usage. Completed text
maps to `completed`. A refusal maps to `content_filtered` and its refusal text
is preserved as an evaluation result. Incomplete output maps to `length_limit`
for `max_output_tokens`, `content_filtered` for `content_filter`, and `other` for
other reasons; available partial text, usage, and response ID are retained.
Provider execution failures become safe adapter errors.

Run mocked tests with `.venv/bin/pytest -q tests/test_openai_adapter.py` or the
full suite with `.venv/bin/pytest -q`. These tests need no OpenAI credentials and
make no paid requests. Any optional live smoke test must be explicitly enabled
with a dedicated test key and may incur charges; no live test is included here.

### Anthropic provider adapter (P2-07)

Install the pinned `anthropic==2.18.0` dependency from `requirements.txt`.
Store an Anthropic API key in a tenant-owned `ProviderConfiguration` encrypted
credential field. Resolve it with `resolve_provider_configuration(...)`, then
call `register_anthropic(registry)` and resolve the adapter using that authorized
runtime configuration. Missing credentials never fall back to an environment key.

`execute_generation(adapter, request)` calls the non-streaming Messages API;
`execute_token_count(adapter, request)` separately calls the native token-counting
API. Both use the same model, user content and optional system prompt. Dataset
context stays in user content. Anthropic requests require a positive
`max_output_tokens`. The pinned SDK does not expose temperature or top-p on this
Messages method, so a supplied temperature is rejected. The common request has
no top-p field. Runtime provider settings are also rejected. Streaming, tools,
multimodal inputs, and active prompt caching are unsupported.

The adapter combines text blocks in order and preserves the provider model,
response ID, stop reason and reported usage. Cached input is included once in
total input usage. The common executor owns latency, deadline and cancellation.
SDK retries are disabled and clients are closed after each call. Provider errors
are normalized to safe adapter errors.

Run mocked tests with `.venv/bin/pytest -q tests/test_anthropic_adapter.py` or
run the full suite with `.venv/bin/pytest -q`. Neither needs a live Anthropic key.

### Google Gemini provider adapter (P2-08)

Install the pinned `google-genai==2.33.0` dependency from `requirements.txt`.
Store a Gemini Developer API key in a tenant-owned `ProviderConfiguration` using
its encrypted credential field. Resolve it with
`resolve_provider_configuration(...)`, call `register_google(registry)`, and
resolve the adapter using the authorized runtime configuration. The key is
passed explicitly to the SDK. Missing keys cannot fall back to environment or
Vertex AI credentials.

`execute_generation(adapter, request)` uses async Gemini text generation;
`execute_token_count(adapter, request)` independently uses native input token
counting. Both use the same composed user content and system instruction.
Optional `temperature` and `max_output_tokens` values are sent only when set.
Runtime provider settings are unsupported and rejected. Streaming, tools,
multimodal input, Vertex AI, and provider-specific thinking settings are outside
this adapter's scope.

Generation preserves the provider's reported total tokens and records cached
input and reasoning tokens as breakdowns. It excludes thinking parts from
response text. Safety blocks map to `content_filtered`; maximum-token output
retains available partial text. The common executor owns deadline, cancellation,
and latency. SDK retries are disabled and async clients close after each call.
Run `.venv/bin/pytest -q tests/test_google_adapter.py` for mocked, network-free
coverage or `.venv/bin/pytest -q` for the full suite.

### Provider configurations (P2-09)

Tenant owners and admins manage reusable provider credentials and generation
defaults at `/api/v1/tenants/{tenant_id}/provider-configurations`. The API
supports POST and GET on the collection, and GET, PATCH and DELETE on an ID.
Collection GET uses `limit` (1–100, default 50) and `offset` (default 0).
Use a bearer access token. Evaluators and viewers cannot manage configurations.

Set `PROVIDER_CREDENTIAL_ENCRYPTION_KEY` to a Fernet key before creating or
replacing credentials. The API encrypts `api_key` at rest and never returns it.
Keep the key available to the process for later authorized resolution. A
missing or invalid encryption key makes credential writes and resolution fail.

Example request (the credential shown is a placeholder):

```json
{
  "name": "Gemini Testing",
  "provider": "google",
  "model": "gemini-3.1-flash-lite",
  "api_key": "<tenant-supplied-api-key>",
  "max_output_tokens": 1024,
  "is_active": true
}
```

Responses contain safe metadata, including `has_credentials`, but no key or
ciphertext. PATCH can change the name, model, optional defaults, key, and active
state. Omitted fields stay unchanged; `null` clears an optional default. The
provider cannot change after creation. Anthropic requires `max_output_tokens`
and does not accept temperature. Configuration CRUD makes no provider call.

Configurations created before P2-09 retain a null model until explicitly
updated; they cannot resolve for execution until a model is set. Existing
`experiment_models.model_name` remains the experiment-specific model selection.
P2-10 stores the selected model and supported inference defaults in
`experiment_models.model_name` and `parameters` when a configuration is attached.
Future execution must use those stored values with the referenced configuration's
live, authorized provider identity and credentials. The current configuration
resolver returns live model/default values and must not override an experiment's
stored selection when execution is implemented.
The database rejects deletion of configurations referenced by experiment
models. Historical experiment reproducibility must use experiment-specific
selections and snapshots when those workflows are implemented.
