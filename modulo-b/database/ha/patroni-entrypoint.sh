#!/bin/sh
set -eu

install -d -m 700 -o postgres -g postgres "$PGDATA"
exec su-exec postgres /opt/patroni/bin/patroni /etc/patroni
