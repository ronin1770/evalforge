#!/usr/bin/env bash
set -euo pipefail
repo_root="$(cd "$(dirname "$0")/../.." && pwd)"
frontend_dir="$repo_root/frontend"
python_bin="$repo_root/.venv/bin/python"
if [[ ! -x "$python_bin" ]]; then python_bin=python3; fi
schema_file="$(mktemp)"
trap 'rm -f "$schema_file"' EXIT
(cd "$repo_root" && "$python_bin" -c 'import json; from app.main import app; print(json.dumps(app.openapi()))') > "$schema_file"
(cd "$frontend_dir" && corepack pnpm exec openapi-typescript "$schema_file" -o src/lib/api.generated.ts)
(cd "$frontend_dir" && corepack pnpm exec prettier --write src/lib/api.generated.ts >/dev/null)
