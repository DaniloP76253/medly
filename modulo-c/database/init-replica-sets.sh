#!/bin/sh
set -eu

echo "Inicializando los Replica Sets de configuración y shards..."
mongosh --quiet --host config-1:27019 /scripts/init/00-init-replica-sets.js
