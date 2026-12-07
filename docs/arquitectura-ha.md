# Alta disponibilidad de Medly

## Arquitectura desplegada

El Compose de demostración ejecuta dos gateways, dos instancias del módulo B,
dos del módulo C y las bases de datos en un único host. Las réplicas mejoran la
disponibilidad ante la caída de un contenedor, pero no protegen ante la caída
del host.

| Capa | Implementación |
|---|---|
| Entrada web | Frontend Nginx en `localhost:3000`; HAProxy API en `localhost:8081`. |
| Gateways | Dos instancias A balanceadas por HAProxy. |
| Aplicaciones | Dos instancias de B y dos de C balanceadas por el HAProxy interno. |
| PostgreSQL | Un primario y una réplica gestionados por Patroni, con endpoint estable `pg-router:5432`. |
| MongoDB | Replica Set `rs0` de tres miembros, con elección automática y escrituras con mayoría. |

## Redes Docker

Compose segmenta la conectividad en cuatro redes:

- `frontend`: Nginx y HAProxy de entrada.
- `servicios`: gateways, B, C, HAProxy interno y monitor.
- `postgresql`: B, monitor, inicializador SQL, Patroni, etcd y HAProxy SQL.
- `mongodb`: C, inicializador MongoDB y los tres miembros de `rs0`.

Las redes de servicios y datos son internas. Solo el frontend y el gateway
publican puertos al host; las bases de datos no.

## Failover y resiliencia

Patroni coordina la promoción automática de la réplica PostgreSQL. HAProxy
consulta el endpoint Patroni `/primary` y dirige las conexiones nuevas al nodo
activo. B siempre usa `pg-router:5432`, por lo que un cambio de primario no
requiere reiniciar la aplicación. Las conexiones que estaban abiertas durante
la elección pueden fallar y deben volver a establecerse.

MongoDB elige un primario para `rs0`; el driver usa los tres nodos como semillas
y `writeConcern=majority`. El monitor consulta los roles y disponibilidad de
las bases de datos y aplicaciones, y conserva transiciones observadas para el
dashboard. Los reintentos, backoff, circuit breaker, timeouts e idempotencia
del gateway reducen errores transitorios y duplicados.

## Dashboard y pruebas

El dashboard muestra las réplicas de A, B y C, roles de bases de datos,
disponibilidad e historial de failover observado. El controlador local permite
detener o iniciar contenedores para pruebas manuales de resiliencia.

La prueba automatizada `test-containers.sh` valida configuración, salud y el
flujo CRUD integrado con persistencia en PostgreSQL y MongoDB. Las pruebas de
carga, las fallas automatizadas de cada réplica, las métricas TPS/latencia/RTO/
RPO y el uso de recursos siguen pendientes; no se deben presentar objetivos
como resultados medidos. Ver [resultados y escenarios pendientes](resultados-pruebas.md).

## Escalabilidad MongoDB

El despliegue actual conserva el Replica Set de tres miembros. El sharding no
se activa hasta confirmar con el profesor que es necesario. Se conserva una
implementación alternativa en los scripts de inicialización del módulo C; para
usarla habría que adaptar Compose, monitor, pruebas y migración de datos.

## Evolución

- Ejecutar nodos en hosts diferentes para tolerar la caída de un host.
- Medir RTO/RPO, TPS, latencias p95/p99, errores HTTP 5xx, CPU/RAM e integridad.
- Automatizar las pruebas de caída, degradación de red y escalamiento progresivo.
- Evaluar el sharding de MongoDB según los requisitos de la entrega.
