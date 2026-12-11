# Tenant management

P1-05 adds tenant creation, listing, retrieval, metadata editing, deactivation,
and reactivation. Start with a migrated database and a running EvalForge API.
[Local setup](README.md#postgresql-database-setup-and-migrations)

## Tenant API

Apply the Alembic migrations, register or sign in, and send your access token as
`Authorization: Bearer <access_token>`. The default API prefix is `/api/v1`.

| Method | Path under the API prefix | Access |
| --- | --- | --- |
| POST | `/tenants` | Active user. Creates an active tenant and assigns the caller its active Owner membership in one transaction. |
| GET | `/tenants` | Active user. Lists tenants visible through active memberships. |
| GET | `/tenants/{tenant_id}` | Active member. Inactive tenant metadata is visible only to Owners. |
| PATCH | `/tenants/{tenant_id}` | Owner or Admin of an active tenant. |
| POST | `/tenants/{tenant_id}/deactivate` | Owner with an active membership. |
| POST | `/tenants/{tenant_id}/reactivate` | Owner with an active membership. |

Create a tenant with a request such as
`{"name":"Research Team","slug":"research-team","description":"Evaluation workspace"}`.
Names are trimmed and limited to 150 characters on API writes. Slugs are trimmed,
lowercased, and limited to 100 characters. Use ASCII letters or digits separated
by single hyphens. Slugs are immutable and remain reserved after deactivation.
Duplicate slugs return HTTP 409 without details about the existing tenant.
Descriptions are optional and limited to 2,000 characters. PATCH accepts only
`name` and `description` and allows clearing the description with JSON `null`.

List responses are arrays sorted by creation time and then tenant ID. Use `limit`
(1–100, default 50) and `offset` (default 0). A tenant outside the caller's
visibility returns HTTP 404. A visible tenant operation that requires a different
role returns HTTP 403. Deactivation retains memberships, sets `deactivated_at`,
and blocks ordinary tenant operations. Reactivation clears `deactivated_at`.
Repeating either lifecycle action in its target state preserves timestamps.
The Owner exception for inactive tenants applies to tenant metadata and lifecycle.

Tenant HTTP queries enforce membership and lifecycle authorization at the
application layer. PostgreSQL row-level security is optional defense in depth.
Experiment and evaluation resources will need their own tenant-scoped queries,
database ownership constraints, and isolation tests.

## Automated tests

Run the PostgreSQL tenant tests against a disposable database provisioned and
migrated using the repository's PostgreSQL setup instructions. Set `TENANT_TEST_DATABASE_URL` to the runtime role
URL and `TENANT_TEST_ADMIN_DATABASE_URL` to a login that can seed and clean up
fixtures in that database. Then run `python -m pytest tests/test_tenant_api.py`.
[PostgreSQL setup](README.md#postgresql-database-setup-and-migrations)

## Two-tenant isolation smoke test

Run this in Bash with the API listening on port 8000 and with `curl` and `jq`
installed. The script registers two test users and creates one tenant for each.
These records remain in the database after the test.

```bash
(
  set -euo pipefail
  API=http://127.0.0.1:8000/api/v1
  RUN="$(date +%s)-$$"

  register_and_login() {
    local payload
    payload=$(jq -n --arg email "$1" \
      '{email: $email, password: "Local-Tenant-Test-42"}')

    curl -fsS "$API/auth/register" \
      -H 'Content-Type: application/json' -d "$payload" >/dev/null
    curl -fsS "$API/auth/login" \
      -H 'Content-Type: application/json' -d "$payload" |
      jq -er '.access_token'
  }

  create_tenant() {
    curl -fsS "$API/tenants" \
      -H "Authorization: Bearer $1" \
      -H 'Content-Type: application/json' \
      -d "$(jq -n --arg name "$2" --arg slug "$3" '{name: $name, slug: $slug}')" |
      jq -er '.id'
  }

  check_status() {
    local expected="$1" label="$2" actual
    shift 2
    actual=$(curl -sS -o /dev/null -w '%{http_code}' "$@")
    printf '%-38s HTTP %s (expected %s)\n' "$label" "$actual" "$expected"
    [[ "$actual" == "$expected" ]]
  }

  TOKEN_A=$(register_and_login "tenant-a-$RUN@example.com")
  TOKEN_B=$(register_and_login "tenant-b-$RUN@example.com")
  TENANT_A=$(create_tenant "$TOKEN_A" "Tenant A" "tenant-a-$RUN")
  TENANT_B=$(create_tenant "$TOKEN_B" "Tenant B" "tenant-b-$RUN")
  AUTH_A="Authorization: Bearer $TOKEN_A"
  AUTH_B="Authorization: Bearer $TOKEN_B"

  curl -fsS "$API/tenants" -H "$AUTH_A" |
    jq -e --arg id "$TENANT_A" 'map(.id) == [$id]' >/dev/null
  echo 'User A list contains only Tenant A'

  curl -fsS "$API/tenants" -H "$AUTH_B" |
    jq -e --arg id "$TENANT_B" 'map(.id) == [$id]' >/dev/null
  echo 'User B list contains only Tenant B'

  check_status 200 'User A reads Tenant A' "$API/tenants/$TENANT_A" -H "$AUTH_A"
  check_status 200 'User B reads Tenant B' "$API/tenants/$TENANT_B" -H "$AUTH_B"
  check_status 404 'User A reads Tenant B' "$API/tenants/$TENANT_B" -H "$AUTH_A"
  check_status 404 'User B reads Tenant A' "$API/tenants/$TENANT_A" -H "$AUTH_B"

  check_status 404 'User A tries to edit Tenant B' \
    -X PATCH "$API/tenants/$TENANT_B" -H "$AUTH_A" \
    -H 'Content-Type: application/json' -d '{"name":"Unauthorized edit"}'

  check_status 404 'User B tries to deactivate Tenant A' \
    -X POST "$API/tenants/$TENANT_A/deactivate" -H "$AUTH_B"

  curl -fsS "$API/tenants/$TENANT_A" -H "$AUTH_A" |
    jq -e '.is_active == true' >/dev/null
  curl -fsS "$API/tenants/$TENANT_B" -H "$AUTH_B" |
    jq -e '.name == "Tenant B"' >/dev/null

  echo 'PASS: Tenant lists, reads, and writes are isolated through the API.'
)
```

### Observed output

```text
User A list contains only Tenant A
User B list contains only Tenant B
User A reads Tenant A                  HTTP 200 (expected 200)
User B reads Tenant B                  HTTP 200 (expected 200)
User A reads Tenant B                  HTTP 404 (expected 404)
User B reads Tenant A                  HTTP 404 (expected 404)
User A tries to edit Tenant B          HTTP 404 (expected 404)
User B tries to deactivate Tenant A    HTTP 404 (expected 404)
PASS: Tenant lists, reads, and writes are isolated through the API.
```

The script checks the final state before printing PASS. Tenant A is still active,
and Tenant B retains its original name.

## User management

These routes use the default `/api/v1` prefix and require an active account
authenticated with a bearer token.

| Method | Path | Behavior |
| --- | --- | --- |
| GET | `/users/me` | Returns ID, email, display name, account status, and UTC creation and modification timestamps. |
| PATCH | `/users/me` | Accepts only `{"display_name": "Ada Lovelace"}`. The trimmed name must be 1–255 characters. |
| GET | `/tenants/{tenant_id}/users` | Lists active members of an active tenant for its Owners and Admins. |
| GET | `/tenants/{tenant_id}/users/{user_id}` | Retrieves one member under the same authorization rules. |

Display names are initially `null` for existing and newly registered accounts.
Directory responses include ID, display name, email, and global account status.
An inactive account still appears when its membership is active.

Pass `search` for a case-insensitive substring match on name or email. Results
are ordered by user ID. The response includes `items`, `page`, `page_size`,
and the matching `total` within the tenant. Pagination starts at page 1,
defaults to 20 items per page, and allows up to 100. An out-of-range page
returns an empty `items` array. Tenant access follows the P1-05 visibility
rules. An absent user and a user outside the directory both return HTTP 404.

Global account activation and deactivation are deferred until the application
has trusted platform administrator authorization. Tenant Owner and Admin
roles provide tenant-scoped permissions. Enabling global status changes also
requires atomic refresh-session revocation, access-token invalidation that
survives reactivation, and account-change auditing.

## User management smoke test (P1-06)

Use a local test database and a running API. From the repository root, run
`.venv/bin/alembic upgrade head` against the same database the API uses.
Revision `20261209_0005` adds `users.display_name`, which login also reads.
Run the following block in Bash with `curl` and `jq` installed. It creates a
test account and a tenant that remain in the database afterward.

```bash
(
  set -euo pipefail
  API=http://127.0.0.1:8000/api/v1
  RUN="$(date +%s)-$$"
  EMAIL="user-management-$RUN@example.com"
  CREDENTIALS=$(jq -n --arg email "$EMAIL" \
    '{email: $email, password: "Local-User-Test-42"}')

  # Register, then log in and capture the raw access token.
  curl -fsS "$API/auth/register" \
    -H 'Content-Type: application/json' -d "$CREDENTIALS" | jq
  TOKEN=$(curl -fsS "$API/auth/login" \
    -H 'Content-Type: application/json' -d "$CREDENTIALS" |
    jq -er '.access_token')
  AUTH="Authorization: Bearer $TOKEN"

  # Read the profile and capture the user ID for the detail request.
  PROFILE=$(curl -fsS "$API/users/me" -H "$AUTH")
  USER_ID=$(jq -er '.id' <<< "$PROFILE")
  jq -e '.display_name == null' <<< "$PROFILE" >/dev/null
  jq . <<< "$PROFILE"

  # Update the display name and verify the response contains the trimmed name.
  curl -fsS -X PATCH "$API/users/me" \
    -H "$AUTH" -H 'Content-Type: application/json' \
    -d '{"display_name":"  FM  "}' |
    jq -e --arg id "$USER_ID" 'select(.id == $id and .display_name == "FM")'

  # The new account starts with no visible tenants.
  curl -fsS "$API/tenants" -H "$AUTH" | jq -e 'select(. == [])'

  # Create a tenant and capture its ID. The API assigns this account as Owner.
  TENANT_ID=$(curl -fsS "$API/tenants" \
    -H "$AUTH" -H 'Content-Type: application/json' \
    -d "$(jq -n --arg slug "user-directory-$RUN" \
      '{name: "User Directory Test", slug: $slug}')" | jq -er '.id')
  printf 'Tenant ID: %s\n' "$TENANT_ID"

  # Search by display name without matching case. Expect one result.
  curl -fsS -G "$API/tenants/$TENANT_ID/users" -H "$AUTH" \
    --data-urlencode 'search=fm' --data-urlencode 'page_size=1' |
    jq -e --arg id "$USER_ID" \
      'select(.total == 1 and .page == 1 and .page_size == 1 and
        (.items | map(.id) == [$id]))'

  # Retrieve the same user through the tenant directory.
  curl -fsS "$API/tenants/$TENANT_ID/users/$USER_ID" -H "$AUTH" |
    jq -e --arg id "$USER_ID" --arg email "$EMAIL" \
      'select(. == {id: $id, email: $email, display_name: "FM", is_active: true})'

  echo 'PASS: Profile update, directory search, and user lookup.'
)
```

Profile and directory requests return HTTP 200 when the checks pass. For an
existing tenant, use an account with an active Owner or Admin membership. The
directory returns HTTP 404 when the tenant is unavailable to the account and
HTTP 403 when the active member lacks the required role. A search with no
matches returns HTTP 200 with an empty `items` array.

For automated coverage, run
`.venv/bin/python -m pytest tests/test_user_api.py -q -rs`. The PostgreSQL
integration test uses the two database URLs described under
[Automated tests](#automated-tests).

## Tenant context and data isolation smoke test (P1-09)

This is the third manual tenant test. Start with a migrated database and the API
running at `http://127.0.0.1:8000`. Run the block in Bash with `curl` and `jq`
installed. It registers three accounts from scratch; no login is needed before
starting. The accounts, tenants, and memberships remain in the API database. Use
a local test database if you do not want these records in your regular database.

```bash
(
  set -euo pipefail
  API='http://127.0.0.1:8000/api/v1'
  RUN="$(date +%s)-$$"
  read -rsp 'Password for the three test accounts: ' TEST_PASSWORD
  printf '\n'

  register_and_login() {
    local payload
    payload=$(jq -n --arg email "$1" --arg password "$TEST_PASSWORD" \
      '{email: $email, password: $password}')
    curl -fsS "$API/auth/register" -H 'Content-Type: application/json' \
      --data-binary "$payload" >/dev/null
    curl -fsS "$API/auth/login" -H 'Content-Type: application/json' \
      --data-binary "$payload" | jq -er '.access_token'
  }

  create_tenant() {
    curl -fsS "$API/tenants" -H "Authorization: Bearer $1" \
      -H 'Content-Type: application/json' \
      --data-binary "$(jq -n --arg slug "$2" \
        '{name: "P1-09 test", slug: $slug}')" | jq -er '.id'
  }

  check_status() {
    local expected="$1" label="$2" actual
    shift 2
    actual=$(curl -sS -o /dev/null -w '%{http_code}' "$@")
    printf '%-40s HTTP %s (expected %s)\n' "$label" "$actual" "$expected"
    [[ "$actual" == "$expected" ]]
  }

  TOKEN_A=$(register_and_login "p109-owner-a-$RUN@example.com")
  TOKEN_B=$(register_and_login "p109-owner-b-$RUN@example.com")
  TOKEN_SHARED=$(register_and_login "p109-shared-$RUN@example.com")
  unset TEST_PASSWORD
  AUTH_A="Authorization: Bearer $TOKEN_A"
  AUTH_B="Authorization: Bearer $TOKEN_B"
  AUTH_SHARED="Authorization: Bearer $TOKEN_SHARED"
  SHARED_ID=$(curl -fsS "$API/users/me" -H "$AUTH_SHARED" | jq -er '.id')
  TENANT_A=$(create_tenant "$TOKEN_A" "p109-a-$RUN")
  TENANT_B=$(create_tenant "$TOKEN_B" "p109-b-$RUN")
  A="$API/tenants/$TENANT_A"
  B="$API/tenants/$TENANT_B"

  check_status 401 'No token' "$A"
  check_status 200 'Owner A reads A' "$A" -H "$AUTH_A"
  check_status 404 'Owner A cannot read B' "$B" -H "$AUTH_A"

  MEMBERSHIP_A=$(curl -fsS "$A/memberships" -H "$AUTH_A" \
    -H 'Content-Type: application/json' \
    --data-binary "$(jq -n --arg user_id "$SHARED_ID" \
      '{user_id: $user_id, role: "admin"}')" | jq -er '.id')
  curl -fsS "$B/memberships" -H "$AUTH_B" \
    -H 'Content-Type: application/json' \
    --data-binary "$(jq -n --arg user_id "$SHARED_ID" \
      '{user_id: $user_id, role: "viewer"}')" >/dev/null

  check_status 200 'Shared user reads A' "$A" -H "$AUTH_SHARED"
  check_status 200 'Shared user reads B' "$B" -H "$AUTH_SHARED"
  check_status 200 'Shared admin lists A members' \
    "$A/memberships" -H "$AUTH_SHARED"
  check_status 403 'Shared viewer cannot list B members' \
    "$B/memberships" -H "$AUTH_SHARED"
  check_status 404 'Owner A cannot list B members' \
    "$B/memberships" -H "$AUTH_A"
  check_status 404 'A membership ID cannot update B' \
    -X PATCH "$B/memberships/$MEMBERSHIP_A" -H "$AUTH_B" \
    -H 'Content-Type: application/json' --data-binary '{"role":"viewer"}'
  check_status 404 'Owner A cannot create in B' \
    -X POST "$B/memberships" -H "$AUTH_A" \
    -H 'Content-Type: application/json' \
    --data-binary "$(jq -n --arg user_id "$SHARED_ID" \
      '{user_id: $user_id, role: "admin"}')"
  check_status 404 'Shared user in A is not in B directory' \
    "$B/users/$(curl -fsS "$A/memberships" -H "$AUTH_A" |
      jq -er '.[] | select(.role == "owner") | .user_id')" -H "$AUTH_B"
  check_status 422 'Invalid tenant ID' \
    "$API/tenants/invalid/memberships" -H "$AUTH_A"
  echo 'PASS: Tenant context and existing-resource isolation checks.'
)
```

Access tokens expire after 15 minutes by default. If the script pauses long
enough to receive HTTP 401 after login, rerun it with fresh test accounts.

For automated checks, run:

```bash
.venv/bin/ruff check app tests/test_tenant_context.py
.venv/bin/python -m pytest -q
```

The PostgreSQL integration tests require `TENANT_TEST_DATABASE_URL` and
`TENANT_TEST_ADMIN_DATABASE_URL` to point to a migrated, disposable test
database. Without those settings, pytest skips the database-backed isolation
tests. See [Automated tests](#automated-tests) for setup.

The current implementation isolates existing tenant metadata, memberships, and
user-directory operations. It provides a validated tenant context and reusable
query scoping for future tenant-owned resources. Experiment and evaluation
models and APIs do not exist yet, so their list, read, create, update, delete,
and related-resource isolation still need implementation and dedicated tests
when those resources are designed. This test does not claim to verify them.
