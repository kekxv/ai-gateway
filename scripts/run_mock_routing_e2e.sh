#!/usr/bin/env bash
set -Eeuo pipefail

repo_root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
container_name="gateway-mock-e2e-$$"
runtime_dir=$(mktemp -d "${TMPDIR:-/tmp}/gateway-mock-e2e.XXXXXX")
mysql_root_password=$(openssl rand -hex 24)
test_db_password=$(openssl rand -hex 24)
api_port=${MOCK_E2E_API_PORT:-18080}
api_pid=''
container_owned=false

cd "$repo_root"

cleanup() {
  local status=$?
  if [[ -n "$api_pid" ]]; then
    kill "$api_pid" 2>/dev/null || true
    wait "$api_pid" 2>/dev/null || true
  fi
  if [[ "$container_owned" == true ]]; then
    docker rm --force --volumes "$container_name" >/dev/null 2>&1 || true
  fi
  rm -rf "$runtime_dir"
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if docker ps -a --format '{{.Names}}' | rg -q "^${container_name}$"; then
  printf 'Refusing to reuse existing container %s\n' "$container_name" >&2
  exit 1
fi

node --input-type=module -e '
  import { createServer } from "node:net";
  const server = createServer();
  server.once("error", error => { console.error(error.message); process.exitCode = 1; });
  server.listen(Number(process.argv[1]), "127.0.0.1", () => server.close());
' "$api_port"

docker run --detach --name "$container_name" \
  --publish 127.0.0.1::3306 \
  --env MYSQL_ROOT_PASSWORD="$mysql_root_password" \
  --env MYSQL_DATABASE=gateway_test \
  --env MYSQL_USER=gateway \
  --env MYSQL_PASSWORD="$test_db_password" \
  mysql:8.4 >/dev/null
container_owned=true

for attempt in $(seq 1 90); do
  if docker exec "$container_name" mysqladmin ping --silent \
    --host 127.0.0.1 --user gateway --password="$test_db_password" >/dev/null 2>&1; then
    break
  fi
  if [[ "$attempt" == 90 ]]; then
    printf 'Temporary MySQL did not become ready\n' >&2
    exit 1
  fi
  sleep 1
done

mysql_port=$(docker port "$container_name" 3306/tcp | sed 's/.*://')
docker exec "$container_name" mysql --user root --password="$mysql_root_password" \
  --execute "CREATE DATABASE gateway_browser_test; GRANT ALL PRIVILEGES ON gateway_browser_test.* TO 'gateway'@'%';"

export PYTHONPATH="$repo_root/src"
export UV_PROJECT_ENVIRONMENT="$runtime_dir/venv"
export GATEWAY_DATABASE_URL="mysql+asyncmy://gateway:${test_db_password}@127.0.0.1:${mysql_port}/gateway_browser_test"
export GATEWAY_TEST_DATABASE_URL="mysql+asyncmy://gateway:${test_db_password}@127.0.0.1:${mysql_port}/gateway_test"
export GATEWAY_JWT_SECRET="$(openssl rand -hex 32)"
export GATEWAY_ENCRYPTION_KEY="$(uv run --frozen python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"
export GATEWAY_AUTH_RATE_LIMIT_MAX_REQUESTS=1000
export E2E_ADMIN_EMAIL="mock-e2e-$$@example.test"
export E2E_ADMIN_PASSWORD="Mock-E2E-$(openssl rand -hex 12)!"
export CONSOLE_BASE_URL="http://127.0.0.1:${api_port}/console/"

npm --prefix frontend run test:mock
if [[ "${MOCK_E2E_BACKEND_TESTS:-0}" == 1 ]]; then
  uv run --frozen pytest -q
fi
uv run --frozen alembic upgrade head
npm --prefix frontend run build
uv run --frozen uvicorn ai_gateway.main:app --host 127.0.0.1 --port "$api_port" \
  --no-access-log >"$runtime_dir/api.log" 2>&1 &
api_pid=$!

for attempt in $(seq 1 60); do
  if ! kill -0 "$api_pid" 2>/dev/null; then
    cat "$runtime_dir/api.log" >&2
    exit 1
  fi
  if curl --silent --fail "http://127.0.0.1:${api_port}/health" >/dev/null; then
    break
  fi
  if [[ "$attempt" == 60 ]]; then
    cat "$runtime_dir/api.log" >&2
    printf 'Gateway API did not become ready\n' >&2
    exit 1
  fi
  sleep 1
done

npm --prefix frontend run e2e -- --workers=1
