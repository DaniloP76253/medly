# Alta disponibilidad y escalabilidad de Medly

## Alcance del Compose local

El Compose levanta dos gateways, una instancia de B, una instancia de C y las
capas de datos con alta disponibilidad. Todos los contenedores siguen
ejecutándose en un único host: las réplicas de datos permiten practicar
elecciones y recuperación de procesos, pero no protegen contra la caída del host.
El diagrama extendido sigue representando la topología objetivo de la
plataforma, no el número de réplicas de aplicación desplegadas en este Compose.

[Diagrama PlantUML: topología extendida](diagramas/arquitectura-ha.puml)

- **Frontend y gateways:** un frontend Nginx publicado en el puerto 3000 y un
  HAProxy publicado en 8081 distribuyen el tráfico entre `gateway-a1` y
  `gateway-a2`.
- **Aplicación:** hay una instancia de `modulo-b` y una de `modulo-c`. B usa
  `db-relacional:5432` como endpoint PostgreSQL estable; C conecta a los dos
  routers MongoDB.
- **PostgreSQL:** tres nodos PostgreSQL 16 gestionados por Patroni comparten
  metadatos de elección en un quorum etcd de tres miembros. La replicación
  síncrona está habilitada y HAProxy enruta conexiones nuevas al nodo cuyo
  endpoint Patroni `/primary` responde correctamente.
- **MongoDB:** tres config servers en `cfgRS`, dos `mongos` y dos shards
  (`shard1RS` y `shard2RS`), cada uno con tres miembros. C usa ambos routers
  como semillas y solicita `retryWrites=true` y `writeConcern=majority`.
- **Redes Docker:** `frontend`, `servicios`, `postgres` y `mongo` limitan la
  conectividad. Gateway une frontend y servicios; B y C solo se conectan a sus
  redes de datos correspondientes, además de servicios.

## Particionamiento de datos

PostgreSQL particiona `citas` con `HASH(cita_id)` en cuatro particiones. La
clave primaria incluye la clave de partición, conservando la unicidad.

MongoDB distribuye `eventos_auditoria` mediante la shard key ranged
`{ citaId: 1 }`. Se usa una clave ranged en vez de hashed para conservar el
índice único compuesto `{ citaId: 1, hashOperacion: 1 }`, que evita duplicar el
hash de una operación para la misma cita y comienza por la shard key. Las
consultas por cita se pueden enrutar a un shard; las consultas globales
requieren consultar varios shards.

## Failover y endpoint estable

Si cae el primario PostgreSQL, Patroni coordina la promoción mediante etcd.
HAProxy comprueba `/primary` en cada nodo y deja de enviar conexiones nuevas al
nodo anterior. B conserva `db-relacional` como host, por lo que la aplicación no
necesita reiniciarse ni conocer qué nodo es el primario. Las conexiones activas
durante la elección pueden fallar y deben volver a abrirse.

Cada Replica Set MongoDB elige su propio primario. `mongos` enruta las
operaciones al shard correspondiente y el driver puede volver a seleccionar un
miembro después de una elección. Las escrituras de auditoría usan mayoría para
reducir la posibilidad de perder escrituras confirmadas.

La comprobación inicial de estos mecanismos se puede hacer con:

```sh
docker compose exec pg-1 curl -fsS http://localhost:8008/cluster
docker compose exec mongos-1 mongosh --quiet --eval "sh.status()"
docker compose exec shard1-1 mongosh --quiet --eval "rs.status()"
docker compose exec shard2-1 mongosh --quiet --eval "rs.status()"
```

Los failovers de base de datos no se registran todavía como eventos persistidos
en el dashboard. Para medirlos, registrar el estado/rol antes y después de
detener un miembro y anotar el tiempo hasta recuperar escrituras.

## Redes

| Red | Miembros principales | Propósito |
|---|---|---|
| `frontend` | frontend, HAProxy de API, gateways | Tráfico de entrada |
| `servicios` | gateways, B, C | Comunicación interna de módulos |
| `postgres` | Patroni, etcd, HAProxy SQL, inicializador | Clúster relacional aislado |
| `mongo` | config servers, shards, mongos, C | Replicación y consultas MongoDB |

Las redes de datos y servicios son internas de Docker. Solo se publican los
puertos del frontend y del gateway; PostgreSQL y MongoDB no exponen puertos al
host.

## Límites y siguientes pasos

- Desplegar nodos de PostgreSQL, etcd y MongoDB en hosts diferentes para
  sobrevivir a una caída de host.
- Añadir al menos dos réplicas de B y C y balancearlas internamente.
- Registrar los cambios de rol de Patroni y MongoDB como eventos del dashboard.
- Medir RTO/RPO, TPS, latencias p95/p99, errores 5xx, CPU/RAM e integridad con
  pruebas de carga y fallos controlados. Los números deben provenir de pruebas,
  no de objetivos asumidos.
- Confirmar con el profesor si este nivel de sharding MongoDB es requerido para
  la entrega; la configuración actual implementa dos shards replicados como
  demostración de escalado horizontal.
