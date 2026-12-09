# Medly — Entrega parcial de arquitectura HA y frontend

Este documento reúne los cambios del prototipo de interfaz y la propuesta de
arquitectura extendida. El [README principal](README.md) conserva las
instrucciones generales del proyecto.

## Estado de la entrega

HAProxy distribuye las peticiones entre dos gateways, dos instancias de B y
dos de C. MongoDB utiliza un Replica Set de tres nodos. PostgreSQL usa un
primario y una réplica para las citas, que se almacenan en cuatro particiones
hash. Todo se ejecuta en un único host Docker.

## Inicio rápido

Requisitos: Docker Engine y Docker Compose v2.

Desde la raíz del proyecto:

```sh
docker compose up --build -d
docker compose ps
```

Si ya se ejecutó una versión anterior, actualiza con el mismo proyecto de
Compose para reutilizar su volumen `pgdata`. Patroni adopta ese volumen y
crea la réplica en `pgdata_replica`. Si la tabla de citas aún es la antigua,
`db-init` la conserva como `citas_legacy` y copia sus filas a la tabla particionada.

Abre el panel en <http://localhost:3000>. El gateway también está publicado en
<http://localhost:8081> por defecto para consultas directas.

Si el puerto `8081` ya está ocupado, guarda `MEDLY_API_PORT=8082` en el archivo
`.env` de la raíz del proyecto. Usa un puerto libre en tu equipo. Docker Compose
lee ese valor en cada arranque.

```sh
docker compose up -d
curl http://localhost:8082/health
```

Para detener el stack sin borrar los datos:

```sh
docker compose down
```

Para reiniciar las bases de datos desde cero y borrar sus volúmenes:

```sh
docker compose down -v
```

## Qué ofrece el frontend

El frontend está en [`frontend/`](frontend/) y usa HTML, CSS, JavaScript y
Nginx. Nginx sirve la SPA en el puerto `3000` y reenvía las llamadas `/api` a
HAProxy dentro de la red Docker, así el navegador usa un único origen.

- **Registro de citas:** formulario para crear una cita individual.
- **Ráfagas:** permite enviar entre 2 y 20 citas concurrentes. El sistema indica
  cuántas se crearon correctamente y cuántas fallaron.
- **Transacciones:** lista las citas recientes y permite cambiar su estado o
  eliminarlas. Cada cita de la tabla puede seleccionarse para completar el
  formulario de gestión.
- **Auditoría:** lista eventos persistidos en MongoDB y permite consultar todos
  los eventos, filtrar por cita, tipo de operación o rango de fechas. Incluye un
  formulario manual para invocar el registro de eventos, útil en demostraciones.
- **Salud:** muestra A1/A2, B1/B2, C1/C2, los dos nodos de PostgreSQL y los tres
  de MongoDB con sus roles. El monitor consulta HAProxy, Patroni y la topología
  del Replica Set de MongoDB.
- **Pruebas de resiliencia:** muestra disponibilidad, estado de Docker y
  controles para detener o levantar un servicio. El historial del monitor
  conserva los últimos 100 cambios de disponibilidad y de primario.

El Replica Set de MongoDB realiza la elección de un nuevo primario si el nodo
actual deja de estar disponible y conserva las escrituras con confirmación de
mayoría.

## Cambios en el backend para el panel

### Endpoints nuevos o extendidos

Las llamadas de la aplicación pasan por Nginx y HAProxy, bajo el prefijo
`/api`. Si caen ambos gateways, HAProxy sirve la salud agregada desde el
monitor. Los controles se conectan al controlador local por separado.

| Método | Ruta bajo `/api` | Función |
|---|---|---|
| `GET` | `/health/gateway` | Comprobar el estado del gateway. |
| `GET` | `/health/dominio` | Comprobar el módulo B y su base de datos. |
| `GET` | `/health/auditoria` | Comprobar el módulo C y MongoDB. |
| `GET` | `/dashboard/health` | Ver salud agregada de servicios y bases de datos. |
| `GET` | `/citas` | Listar citas recientes. |
| `POST` | `/citas` | Crear una cita individual o enviar una ráfaga de citas. |
| `PATCH` | `/citas/{id}/estado` | Cambiar el estado de una cita. |
| `DELETE` | `/citas/{id}` | Eliminar una cita, previa confirmación. |
| `GET` | `/auditoria/eventos` | Consultar todos los eventos. |
| `GET` | `/auditoria/eventos/cita/{citaId}` | Filtrar eventos por cita. |
| `GET` | `/auditoria/eventos/tipo/{tipoOperacion}` | Filtrar por creación, actualización o eliminación. |
| `GET` | `/auditoria/eventos/rango?desde=…&hasta=…` | Filtrar por fechas. |
| `POST` | `/auditoria/eventos` | Registrar manualmente un evento de auditoría. |

Las operaciones normales de cita también generan automáticamente un evento de
auditoría desde el gateway. El registro manual está disponible para probar el
endpoint de auditoría y puede generar eventos que no correspondan a una
transacción real de cita.

El Módulo A y Nginx exponen `GET /health` para comprobar su propia salud.

### Identificación de los nodos

Las respuestas de A, B y C incluyen `X-Node-Id`. El gateway reenvía el nodo de
dominio como `X-Domain-Node` y el nodo de auditoría como `X-Audit-Node` en las
consultas respectivas. Al crear, actualizar o eliminar una cita, el gateway
guarda estos datos en el documento de auditoría:

```json
{
  "nodoGateway": "...",
  "nodoDominio": "...",
  "nodoAuditoria": "..."
}
```

Los eventos antiguos que no tengan estos campos se muestran sin identificador
de nodo.

### Comprobaciones manuales

```sh
curl http://localhost:3000/health
curl http://localhost:3000/api/dashboard/health
curl http://localhost:3000/api/citas
curl http://localhost:3000/api/auditoria/eventos
```

## Probar caídas desde el dashboard

Con el stack levantado, ejecuta desde la raíz del proyecto:

```sh
python3 monitor/control.py
```

Abre [Pruebas de resiliencia](http://localhost:3000/#resiliencia) y pulsa
**Conectar controles**. El panel se publica en la interfaz local. Nginx pasa las
solicitudes al controlador mediante el socket Unix privado `monitor/control.sock`.
El controlador y Nginx usan el mismo UID para acceder al socket. Compose usa
`1000` por defecto. Si tu usuario tiene otro UID, configura `MEDLY_CONTROL_UID`
con el valor de `id -u` antes de recrear el frontend.

**Detener** y **Levantar** actúan
sobre el contenedor seleccionado. El controlador obtiene su identificador
del Compose de Medly para actuar solo sobre ese nodo.

1. Detén B2 y espera a que la columna **Disponibilidad** y el historial
   reflejen la caída. Levántalo y verifica que se registre su recuperación.
2. Para probar PostgreSQL, espera que el secundario se muestre como
   `SECONDARY · síncrona`. Detén el nodo marcado como `PRIMARY`, verifica
   el cambio de primario en el historial y levanta el nodo detenido.
3. Repite con el primario de MongoDB cuando sus dos secundarios estén disponibles.

La columna **Docker** indica el estado del contenedor. **Disponibilidad**
indica el resultado de las comprobaciones del monitor, que pueden tardar
unos segundos más. El historial registra transiciones observadas por el
monitor en `monitor_data`.

### Fedora con SELinux

En Fedora, SELinux puede impedir que Nginx en el contenedor se conecte al
socket Unix del controlador que se ejecuta en el host. Para la demostración,
el override opcional `compose.fedora-demo.yml` desactiva el etiquetado SELinux
solo para el contenedor frontend; no cambia el modo SELinux del sistema ni la
configuración del resto de los servicios.

Recrea el frontend con el override:

```sh
sg docker -c 'docker compose -f docker-compose.yml -f compose.fedora-demo.yml up -d --force-recreate frontend'
```

Inicia el controlador en una terminal aparte con los permisos del grupo Docker
y déjalo ejecutándose mientras uses el panel:

```sh
sg docker -c 'python3 monitor/control.py'
```

Luego pulsa **Conectar controles**. No cierres esa terminal ni pulses Ctrl+C
hasta terminar la demostración. El frontend solo publica su puerto en
`127.0.0.1`; el override es específico para esta demostración local.

```sh
python3 -m unittest discover -s tests -p 'test_dashboard.py'
```

## Arquitectura implementada y evolución futura

Compose separa las redes `frontend`, `servicios`, `postgresql` y `mongodb`.
Ambas instancias de B se conectan a `pg-router:5432`. Patroni usa etcd para
elegir al primario y HAProxy consulta `/primary` para dirigir las conexiones al
nodo con el rol de escritura. Si cambia el primario, B obtiene conexiones nuevas
en el mismo endpoint. Las escrituras en curso pueden necesitar un reintento.

PostgreSQL usa replicación síncrona cuando ambos nodos están disponibles.
Tras promover a la réplica, el nuevo primario puede seguir aceptando escrituras
mientras es el único nodo disponible. Este despliegue usa un solo etcd.
El sharding de MongoDB se mantiene como diseño futuro en
[`docs/segundo-entregable.md`](docs/segundo-entregable.md).

### Comprobar la promoción de PostgreSQL

Usa un entorno de prueba. Identifica al primario antes de detenerlo. PostgreSQL
debe mostrar la réplica como `streaming` y `sync`, y Patroni como `Sync Standby`.

```sh
docker compose run --rm --no-deps db-init psql -d citas_db -c \
  "SELECT application_name, state, sync_state FROM pg_stat_replication;"
docker compose exec db-relacional /opt/patroni/bin/patronictl -c /etc/patroni list
docker compose ps modulo-b modulo-b2
```

Si el primario es `db-relacional`, detenlo y vuelve a lanzar la consulta al
router hasta que responda. Si el primario es `db-replica`, usa ese nombre para
detener y luego levantar el mismo servicio.

```sh
docker compose stop db-relacional
docker compose run --rm --no-deps db-init psql -d citas_db -c \
  "SELECT pg_is_in_recovery() AS en_recuperacion;"
curl -fsS http://localhost:3000/api/citas
docker compose ps modulo-b modulo-b2
docker compose start db-relacional
```

El router debe responder `en_recuperacion = f`. Comprueba que el panel puede
crear una cita y que las dos instancias de B mantienen su tiempo de ejecución.

## Diagramas PlantUML

El diagrama requerido para el informe es
[`arquitectura-simple.puml`](docs/diagramas/arquitectura-simple.puml). Incluye
clientes, balanceador, aplicaciones sin estado, bases de datos y zonas lógicas.

Con PlantUML instalado, se pueden exportar a SVG así:

```sh
plantuml -tsvg docs/diagramas/*.puml
```

## Alcance pendiente

Queda ejecutar los blueprints incluidos en el informe y completar TPS, latencia
p95/p99, errores y RTO con resultados reales. El sharding físico de MongoDB no
forma parte de esta entrega.
