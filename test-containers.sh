#!/usr/bin/env bash

set -Eeuo pipefail

COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.yml}"
GATEWAY_URL="${GATEWAY_URL:-http://localhost:8081}"
WAIT_SECONDS="${WAIT_SECONDS:-180}"
KEEP_RUNNING=true

if [[ "${1:-}" == "--down" ]]; then
  KEEP_RUNNING=false
fi

if ! command -v docker >/dev/null 2>&1; then
  echo "ERROR: Docker no está instalado o no está disponible en PATH." >&2
  exit 1
fi

if ! docker compose version >/dev/null 2>&1; then
  echo "ERROR: Docker Compose v2 no está disponible." >&2
  exit 1
fi

compose() {
  docker compose -f "$COMPOSE_FILE" "$@"
}

cleanup() {
  local exit_code=$?
  if (( exit_code != 0 )); then
    echo
    echo "El test falló. Estado de los contenedores:"
    compose ps || true
    echo
    echo "Últimos logs:"
    compose logs --tail=80 || true
  fi

  if [[ "$KEEP_RUNNING" == false ]]; then
    compose down
  fi

  exit "$exit_code"
}
trap cleanup EXIT

check_http() {
  local method="$1"
  local url="$2"
  local expected_status="$3"
  local payload="${4:-}"
  local response status body

  if [[ -n "$payload" ]]; then
    response="$(curl --silent --show-error \
      --connect-timeout 5 --max-time 15 \
      -X "$method" "$url" \
      -H "Content-Type: application/json" \
      -d "$payload" \
      -w $'\n%{http_code}')"
  else
    response="$(curl --silent --show-error \
      --connect-timeout 5 --max-time 15 \
      -X "$method" "$url" \
      -w $'\n%{http_code}')"
  fi

  status="${response##*$'\n'}"
  body="${response%$'\n'*}"

  if [[ "$status" != "$expected_status" ]]; then
    echo "FAIL: $method $url devolvió HTTP $status; se esperaba $expected_status." >&2
    echo "Respuesta: $body" >&2
    return 1
  fi

  printf 'PASS: %-6s %s (HTTP %s)\n' "$method" "$url" "$status"
  printf '%s' "$body"
}

check_database_value() {
  local description="$1"
  local actual="$2"
  local expected="$3"

  actual="$(printf '%s' "$actual" | tr -d '[:space:]')"
  if [[ "$actual" != "$expected" ]]; then
    echo "FAIL: ${description}; se esperaba '${expected}' y se obtuvo '${actual}'." >&2
    return 1
  fi

  printf 'PASS: %-55s %s\n' "$description" "$actual"
}

echo "Validando configuración de Docker Compose..."
compose config -q

echo "Levantando y construyendo los contenedores..."
compose up -d --build

echo "Esperando contenedores saludables (máximo ${WAIT_SECONDS}s)..."
deadline=$((SECONDS + WAIT_SECONDS))
services=(
  etcd-1 etcd-2 etcd-3
  pg-1 pg-2 pg-3 db-relacional
  modulo-b config-1 config-2 config-3
  shard1-1 shard1-2 shard1-3 shard2-1 shard2-2 shard2-3
  mongos-1 mongos-2 modulo-c
  gateway-a1 gateway-a2 haproxy frontend
)

while (( SECONDS < deadline )); do
  all_healthy=true
  for service in "${services[@]}"; do
    health="$(compose ps -q "$service" | xargs -r docker inspect \
      --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}sin-healthcheck{{end}}')"
    if [[ "$health" != "healthy" ]]; then
      all_healthy=false
      break
    fi
  done

  if [[ "$all_healthy" == true ]]; then
    break
  fi
  sleep 3
done

if [[ "$all_healthy" != true ]]; then
  echo "ERROR: los contenedores no llegaron a healthy dentro del tiempo límite." >&2
  compose ps
  exit 1
fi

echo "Todos los contenedores están saludables."

postgres_primary="$(compose run --rm -T --no-deps db-init psql \
  -h db-relacional -U postgres -d postgres -tAc \
  "SELECT CASE WHEN pg_is_in_recovery() THEN 'false' ELSE 'true' END;")"
check_database_value \
  "El endpoint db-relacional enruta al primario PostgreSQL" \
  "$postgres_primary" \
  "true"

mongo_shards="$(compose exec -T mongos-1 mongosh --quiet --eval \
  "db.getSiblingDB('config').shards.countDocuments({_id: 'shard1RS'}) + db.getSiblingDB('config').shards.countDocuments({_id: 'shard2RS'})")"
check_database_value \
  "MongoDB registró sus dos shards" \
  "$mongo_shards" \
  "2"

mongo_shard_key="$(compose exec -T mongos-1 mongosh --quiet --eval \
  "print(JSON.stringify(db.getSiblingDB('config').collections.findOne({_id: 'medly_audit.eventos_auditoria'}).key))")"
check_database_value \
  "MongoDB usa citaId como shard key" \
  "$mongo_shard_key" \
  '{"citaId":1}'

test_id="test-$(date +%s)"
create_payload="$(cat <<JSON
{
  "paciente_id": "PAC-TEST",
  "medico_id": "MED-TEST",
  "fecha_hora": "2026-10-20T10:30:00Z",
  "motivo": "Prueba automática de contenedores ${test_id}"
}
JSON
)"

echo
echo "Probando flujo integrado a través del gateway ($GATEWAY_URL)..."
create_response="$(check_http POST "$GATEWAY_URL/api/citas" 201 "$create_payload")"
cita_id="$(printf '%s' "$create_response" | sed -nE 's/.*"cita_id"[[:space:]]*:[[:space:]]*"([^"]+)".*/\1/p' | head -n1)"

if [[ -z "$cita_id" ]]; then
  echo "FAIL: la respuesta de creación no contiene data.cita_id." >&2
  echo "Respuesta: $create_response" >&2
  exit 1
fi
echo "      Cita creada: $cita_id"

echo
echo "Verificando persistencia de la misma entrada en ambas bases de datos..."
postgres_count="$(compose run --rm -T --no-deps db-init psql \
  -h db-relacional -U postgres -d citas_db -tAc \
  "SELECT count(*) FROM citas WHERE cita_id = '$cita_id' AND paciente_id = 'PAC-TEST' AND estado = 'PENDIENTE';")"
check_database_value \
  "PostgreSQL contiene la cita $cita_id en estado PENDIENTE" \
  "$postgres_count" \
  "1"

mongo_count="$(compose exec -T mongos-1 mongosh --quiet --eval \
  "db.getSiblingDB('medly_audit').eventos_auditoria.countDocuments({citaId: '$cita_id', tipoOperacion: 'CREACION', estadoCita: 'PENDIENTE', resultado: 'SUCCESS'})")"
check_database_value \
  "MongoDB contiene la auditoría de creación para $cita_id" \
  "$mongo_count" \
  "1"

check_http PATCH "$GATEWAY_URL/api/citas/$cita_id/estado" 200 \
  '{"nuevo_estado":"CONFIRMADA","observacion":"Prueba automática"}' >/dev/null

check_http DELETE "$GATEWAY_URL/api/citas/$cita_id" 200 >/dev/null

echo
echo "Verificando que el gateway rechace datos inválidos..."
check_http POST "$GATEWAY_URL/api/citas" 400 '{"paciente_id":"incompleto"}' >/dev/null

echo
echo "OK: los contenedores y el flujo integrado funcionan correctamente."
