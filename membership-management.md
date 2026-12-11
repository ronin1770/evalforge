# Membership management

An authenticated user creates a tenant and becomes its owner. An owner or admin can add an existing active user to that tenant, list memberships, and change a member's role or status. Admins cannot grant ownership or modify an owner. The last active owner cannot be demoted or suspended.

## Request flow

The process flow shows authentication, membership lookup, permission checking, a tenant-scoped query, and the API response. For the current tenant APIs, a missing or invalid access token returns HTTP 401. A user without an active membership, or one requesting an inaccessible tenant or member, receives HTTP 404. An active member who lacks the required permission receives HTTP 403. Authorized operations execute within the tenant scope. The membership checks in this guide use the current application-level isolation controls.

![Membership authorization process flow](membership-processflow.svg)

## Prepare the API

Run from the repository root with the API database configured in `.env`:

```bash
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload
```

Run the remaining commands in one Bash terminal with `curl` and `jq` installed. Each account and tenant created below remains in the database. The script uses a unique email and tenant slug on each run.

```bash
set -euo pipefail
API='http://127.0.0.1:8000/api/v1'
RUN="$(date +%s)-$$"
JSON_HEADER='Content-Type: application/json'
```

The URL must contain `http://` exactly. Do not put a backslash before the colon. Keep all variables in the same shell session.

## Register and log in as the owner

Choose a password accepted by the registration API. The command prompts without displaying it.

```bash
OWNER_EMAIL="owner-$RUN@example.com"
read -rsp 'Owner password: ' OWNER_PASSWORD
printf '\n'
OWNER_CREDENTIALS=$(jq -n --arg email "$OWNER_EMAIL" \
  --arg password "$OWNER_PASSWORD" \
  '{email: $email, password: $password}')

curl -fsS "$API/auth/register" -H "$JSON_HEADER" \
  --data-binary "$OWNER_CREDENTIALS" | jq .
OWNER_TOKEN=$(curl -fsS "$API/auth/login" -H "$JSON_HEADER" \
  --data-binary "$OWNER_CREDENTIALS" | jq -er '.access_token')
unset OWNER_PASSWORD OWNER_CREDENTIALS
OWNER_AUTH="Authorization: Bearer $OWNER_TOKEN"
curl -fsS "$API/auth/me" -H "$OWNER_AUTH" | jq .
```

Access tokens expire after 15 minutes by default. Log in again if a later request returns HTTP 401.

## Create a tenant and get its ID

```bash
TENANT_ID=$(curl -fsS "$API/tenants" -H "$OWNER_AUTH" \
  -H "$JSON_HEADER" \
  --data-binary "$(jq -n --arg slug "membership-$RUN" \
    '{name: "Membership test", slug: $slug}')" | jq -er '.id')
TENANT="$API/tenants/$TENANT_ID"
printf 'Tenant ID: %s\n' "$TENANT_ID"
curl -fsS "$API/tenants" -H "$OWNER_AUTH" | jq .
```

The creator receives an active owner membership. List memberships to obtain its ID. The `id` field identifies the membership. The `user_id` field identifies the account.

```bash
curl -fsS "$TENANT/memberships" -H "$OWNER_AUTH" | \
  jq '.[] | {membership_id: .id, user_id, role, status}'
OWNER_MEMBERSHIP_ID=$(curl -fsS "$TENANT/memberships" -H "$OWNER_AUTH" | \
  jq -er '.[] | select(.role == "owner") | .id')
printf 'Owner membership ID: %s\n' "$OWNER_MEMBERSHIP_ID"
```

If you already have a tenant, list your visible tenants with `GET /tenants`, choose its `id`, and set `TENANT="$API/tenants/$TENANT_ID"` before listing memberships.

## Register a member and get their user ID

```bash
MEMBER_EMAIL="member-$RUN@example.com"
read -rsp 'Member password: ' MEMBER_PASSWORD
printf '\n'
MEMBER_CREDENTIALS=$(jq -n --arg email "$MEMBER_EMAIL" \
  --arg password "$MEMBER_PASSWORD" \
  '{email: $email, password: $password}')

curl -fsS "$API/auth/register" -H "$JSON_HEADER" \
  --data-binary "$MEMBER_CREDENTIALS" | jq .
MEMBER_TOKEN=$(curl -fsS "$API/auth/login" -H "$JSON_HEADER" \
  --data-binary "$MEMBER_CREDENTIALS" | jq -er '.access_token')
unset MEMBER_PASSWORD MEMBER_CREDENTIALS
MEMBER_AUTH="Authorization: Bearer $MEMBER_TOKEN"
MEMBER_USER_ID=$(curl -fsS "$API/users/me" -H "$MEMBER_AUTH" | jq -er '.id')
printf 'Member user ID: %s\n' "$MEMBER_USER_ID"
```

## Add the member and get their membership ID

An owner or admin can add an existing active user. New memberships start active. Only an owner can assign the `owner` role.

```bash
MEMBER_MEMBERSHIP_ID=$(jq -n --arg user_id "$MEMBER_USER_ID" \
  '{user_id: $user_id, role: "viewer"}' | \
  curl -fsS "$TENANT/memberships" -H "$OWNER_AUTH" \
    -H "$JSON_HEADER" --data-binary @- | jq -er '.id')
printf 'Member membership ID: %s\n' "$MEMBER_MEMBERSHIP_ID"
curl -fsS "$TENANT/memberships" -H "$OWNER_AUTH" | \
  jq '.[] | {membership_id: .id, user_id, role, status}'
```

The add request returns HTTP 201. If it returns HTTP 409, the user already has a membership in that tenant. Find it with:

```bash
curl -fsS "$TENANT/memberships" -H "$OWNER_AUTH" | \
  jq --arg user_id "$MEMBER_USER_ID" \
    '.[] | select(.user_id == $user_id) | {membership_id: .id, role, status}'
```

## Check role changes with the same token

A viewer can read active tenant metadata and receives HTTP 403 for the tenant user directory. Promote the member to admin, then retry using the same member token. The directory request should return HTTP 200.

```bash
curl -sS -o /dev/null -w 'Viewer directory: %{http_code}\n' \
  "$TENANT/users" -H "$MEMBER_AUTH"

curl -fsS -X PATCH "$TENANT/memberships/$MEMBER_MEMBERSHIP_ID" \
  -H "$OWNER_AUTH" -H "$JSON_HEADER" \
  --data-binary '{"role":"admin"}' | jq .

curl -sS -o /dev/null -w 'Admin directory: %{http_code}\n' \
  "$TENANT/users" -H "$MEMBER_AUTH"
```

An admin cannot grant ownership or modify an owner. Both requests should return HTTP 403:

```bash
curl -sS -o /dev/null -w 'Admin grants ownership: %{http_code}\n' \
  -X PATCH "$TENANT/memberships/$MEMBER_MEMBERSHIP_ID" \
  -H "$MEMBER_AUTH" -H "$JSON_HEADER" \
  --data-binary '{"role":"owner"}'

curl -sS -o /dev/null -w 'Admin modifies owner: %{http_code}\n' \
  -X PATCH "$TENANT/memberships/$OWNER_MEMBERSHIP_ID" \
  -H "$MEMBER_AUTH" -H "$JSON_HEADER" \
  --data-binary '{"status":"suspended"}'
```

## Check suspension and owner protection

Suspend the member as the owner. The suspended member's existing token should then receive HTTP 404 for this tenant. Attempting to suspend the sole active owner should return HTTP 409.

```bash
curl -fsS -X PATCH "$TENANT/memberships/$MEMBER_MEMBERSHIP_ID" \
  -H "$OWNER_AUTH" -H "$JSON_HEADER" \
  --data-binary '{"status":"suspended"}' | jq .

curl -sS -o /dev/null -w 'Suspended member tenant access: %{http_code}\n' \
  "$TENANT" -H "$MEMBER_AUTH"

curl -sS -X PATCH "$TENANT/memberships/$OWNER_MEMBERSHIP_ID" \
  -H "$OWNER_AUTH" -H "$JSON_HEADER" \
  --data-binary '{"status":"suspended"}' | jq .
```

The last response should contain `"code": "last_active_owner"`. To restore the test member, use the owner token:

```bash
curl -fsS -X PATCH "$TENANT/memberships/$MEMBER_MEMBERSHIP_ID" \
  -H "$OWNER_AUTH" -H "$JSON_HEADER" \
  --data-binary '{"status":"active","role":"viewer"}' | jq .
```
