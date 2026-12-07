# MongoDB — Módulo C

## Topología activa

El Compose despliega un Replica Set MongoDB de tres miembros (`rs0`) para
`medly_audit`. MongoDB elige automáticamente un primario y conserva dos
secundarios; las escrituras de auditoría solicitan confirmación de mayoría.
Todos los nodos están en un único host, por lo que el despliegue no sobrevive a
la caída completa del host.

La aplicación C se conecta directamente al Replica Set:

```text
mongodb://mongo-1:27017,mongo-2:27017,mongo-3:27017/medly_audit?replicaSet=rs0&retryWrites=true&w=majority
```

Consulta el estado y la elección del Replica Set con:

```sh
docker compose exec mongo-1 mongosh --quiet --eval "rs.status()"
```

Los puertos MongoDB no se publican en el host. La aplicación y las herramientas
de administración se conectan desde la red Docker `mongodb`.

## Escalabilidad

El sharding no está habilitado en el Compose actual. Antes de cambiar la
topología, se debe confirmar con el profesor si el Replica Set satisface la
entrega. Si se requiere sharding, los scripts `init-replica-sets.sh` y
`init-sharded-cluster.sh` contienen una alternativa de dos shards replicados;
esa topología requiere migrar los datos existentes y actualizar el Compose,
el monitor y las pruebas antes de activarse.

No uses `docker compose down -v` salvo que aceptes borrar todos los datos
persistidos, incluidos los de PostgreSQL.
