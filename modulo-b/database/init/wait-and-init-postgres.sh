#!/bin/sh
set -eu

echo "Esperando al primario PostgreSQL detrás de db-relacional..."
until psql -h db-relacional -U postgres -d postgres -tAc "SELECT 1" >/dev/null 2>&1; do
  sleep 2
done

database_exists="$(psql -h db-relacional -U postgres -d postgres -tAc \
  "SELECT 1 FROM pg_database WHERE datname = 'citas_db'")"

if [ "$database_exists" != "1" ]; then
  psql -h db-relacional -U postgres -d postgres -v ON_ERROR_STOP=1 \
    -c "CREATE DATABASE citas_db"
fi

psql -h db-relacional -U postgres -d citas_db -v ON_ERROR_STOP=1 \
  -f /scripts/01-create-partitioned-citas.sql
