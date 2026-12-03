#!/bin/sh
set -eu

echo "Registrando shards y particionando la colección de auditoría..."
mongosh --quiet --host mongos-1:27017 /scripts/init/00-init-sharded-cluster.js
