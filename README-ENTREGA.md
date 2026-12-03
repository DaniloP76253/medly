# Medly — Entrega parcial de arquitectura HA y frontend

Este documento reúne los cambios del prototipo de interfaz y la implementación
actual de alta disponibilidad. El [README principal](README.md) conserva las
instrucciones generales del proyecto.

## Estado de la entrega

El repositorio contiene una implementación académica de alta disponibilidad:
HAProxy distribuye las peticiones entre dos gateways; PostgreSQL usa tres nodos
Patroni, quorum etcd y un endpoint SQL HAProxy; MongoDB usa dos shards replicados,
tres config servers y dos routers `mongos`. B y C todavía ejecutan una instancia
cada uno. Todo se ejecuta en un único host, por lo que no se protege frente a la
caída completa del computador.

## Inicio rápido

Requisitos: Docker Engine y Docker Compose v2.

Desde la raíz del proyecto:

```sh
docker compose up --build -d
docker compose ps
```

El clúster nuevo utiliza volúmenes `pg1_data`–`pg3_data`; el volumen `pgdata`
del Compose anterior no se borra ni se conecta automáticamente al clúster.
Exporta e importa cualquier dato previo antes de cambiar de topología. Una vez
que los datos estén en el clúster activo, `db-init` migra una tabla `citas`
antigua dentro de la base actual: la conserva como `citas_legacy`, crea la
versión particionada y copia las filas. El comando `docker compose down -v` solo
debe usarse cuando se quiera borrar intencionalmente los volúmenes activos.

Abre el panel en <http://localhost:3000>. El gateway también está publicado en
<http://localhost:8081> para consultas directas.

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
- **Salud:** consulta el gateway, los módulos B y C, PostgreSQL y MongoDB; se
  actualiza cada 12 segundos, se puede actualizar manualmente y tiene una
  comprobación individual para cada servicio.
- **Failover:** HAProxy retira un gateway que falle sus comprobaciones HTTP y
  continúa enviando tráfico al gateway saludable.

Cada Replica Set de MongoDB elige un nuevo primario si el actual deja de estar
disponible y conserva las escrituras con confirmación de mayoría. Patroni
promueve un secundario PostgreSQL y el endpoint SQL estable redirige conexiones
nuevas al primario.

## Cambios en el backend para el panel

### Endpoints nuevos o extendidos

Todas las llamadas del navegador pasan por Nginx y el gateway, bajo el prefijo
`/api`. Los botones de comprobación llaman a las rutas individuales de salud;
el panel también consulta el endpoint agregado.

| Método | Ruta relativa al gateway | Función disponible en el frontend |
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

El endpoint de Módulo A `GET /health` permanece disponible para comprobaciones
externas, y Nginx responde `GET /health` en el puerto del frontend. En la
interfaz, la comprobación individual del gateway usa `/api/health/gateway`.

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
curl http://localhost:8081/health
curl http://localhost:8081/api/dashboard/health
curl http://localhost:8081/api/health/gateway
curl http://localhost:8081/api/health/dominio
curl http://localhost:8081/api/health/auditoria
curl http://localhost:8081/api/citas
curl http://localhost:8081/api/auditoria/eventos
```

## Arquitectura implementada y evolución futura

La explicación vigente se encuentra en
[`docs/segundo-entregable.md`](docs/segundo-entregable.md). El Compose implementa
un HAProxy para la API, dos gateways sin estado, un módulo de dominio y un módulo
de auditoría. PostgreSQL tiene tres nodos Patroni con etcd y HAProxy; la tabla de
citas usa cuatro particiones. MongoDB tiene dos shards de tres miembros, tres
config servers, dos routers y una colección `eventos_auditoria` fragmentada por
`{ citaId: 1 }`. El endpoint estable PostgreSQL y los failovers deben validarse
con Docker Compose en un host que disponga de Docker.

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
p95/p99, errores, RTO/RPO e integridad con resultados reales. Las réplicas de B y C
todavía deben agregarse y balancearse. También falta instrumentar y mostrar en
el dashboard los cambios reales de rol/failover de las bases de datos.
