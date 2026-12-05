# MongoDB — Módulo C

El Compose despliega un clúster MongoDB fragmentado para `medly_audit`:

- Un Replica Set de tres miembros para los config servers (`cfgRS`).
- Dos shards (`shard1RS` y `shard2RS`), cada uno con tres miembros.
- Dos routers `mongos` para que las aplicaciones no dependan de un shard o de
  un miembro concreto.
- `eventos_auditoria` se distribuye con shard key `{ citaId: 1 }`; las consultas
  por cita se enrutan al shard correspondiente.

El Replica Set replica los datos y permite la elección de un primario por shard.
El sharding distribuye la capacidad de almacenamiento y escritura entre ambos
shards; no sustituye a la replicación. Todo el despliegue local está en un solo
host y no sobrevive a la caída de ese host.

## Conexión y estado

La aplicación C usa la URI de ambos routers:

```text
mongodb://mongos-1:27017,mongos-2:27017/medly_audit?retryWrites=true&w=majority
```

Consulta la distribución y los miembros desde `mongos-1`:

```sh
docker compose exec mongos-1 mongosh --quiet --eval "sh.status()"
docker compose exec mongos-1 mongosh --quiet --eval \
  "db.getSiblingDB('config').shards.find().toArray()"
```

Para ver los miembros de los shards:

```sh
docker compose exec shard1-1 mongosh --quiet --eval "rs.status()"
docker compose exec shard2-1 mongosh --quiet --eval "rs.status()"
```

Los puertos MongoDB no se publican en el host; la aplicación y las herramientas
de administración se conectan desde los servicios de la red `mongo`.

## Inicialización e índices

`init-replica-sets.sh` ejecuta `init/00-init-replica-sets.js` y espera a que
cada conjunto elija su primario. Después de iniciar los dos routers,
`init-sharded-cluster.sh` ejecuta `init/00-init-sharded-cluster.js`, registra
ambos shards en `mongos`, habilita sharding e inicializa la colección. El índice
único `{ citaId: 1, hashOperacion: 1 }`
mantiene la unicidad por cita y cumple el requisito de prefijo de la shard key.

Los scripts son idempotentes para el mismo conjunto de volúmenes y se ejecutan
automáticamente al iniciar `docker compose up`.

## Persistencia y cambio desde el Replica Set anterior

La topología fragmentada usa volúmenes nuevos para config servers y shards; los
volúmenes anteriores `mongo1_data`, `mongo2_data` y `mongo3_data` no se eliminan
ni se migran automáticamente. Si el Replica Set anterior contiene auditorías
que deban conservarse, exporta y migra los datos con `mongodump`/`mongorestore`
antes de cambiar el servicio. No uses `docker compose down -v` salvo que aceptes
borrar todos los datos persistidos, incluidos los de PostgreSQL.

El despliegue actual elige sharding para demostrar escalabilidad horizontal.
La réplica de tres miembros por shard aporta alta disponibilidad; para un
entorno productivo, cada miembro debe ubicarse en hosts diferentes y contar con
credenciales, TLS, almacenamiento y monitorización adecuados.
