# Medly - Plataforma de gestión de consultas médicas

Medly es una arquitectura de microservicios con gateways, servicios de dominio y servicios de auditoría. Usa PostgreSQL para las citas y un Replica Set de MongoDB para la trazabilidad.

El resumen de la entrega de frontend y arquitectura HA está en
[`README-ENTREGA.md`](./README-ENTREGA.md).

## Arquitectura y puertos

|**Componente**|**Tecnología**|**Puerto dentro de Docker**|**Puerto en el host**|
|---|---|---|---|
|Frontend - Panel de operaciones|HTML, CSS, JavaScript + Nginx|`8080`|`127.0.0.1:3000`|
|Módulo A - API Gateway|Node.js + Express|`8080`|`8081` por defecto, vía HAProxy|
|Módulo B - Servicio de dominio|Python + FastAPI|`5000`|Privado|
|Módulo C - Auditoría|Java 17 + Spring Boot|`6001`|Privado|
|PostgreSQL|PostgreSQL 16 + Patroni|`5432`|Privado|
|MongoDB|MongoDB Replica Set|`27017`|Privado|

El panel está disponible en `http://localhost:3000`. Para pruebas directas de
la API, HAProxy usa `http://localhost:8081` por defecto. Puedes configurarlo con
`MEDLY_API_PORT`.

### Comunicación interna por DNS de Docker

Los servicios se localizan por su nombre de Compose en las redes que comparten.

- `frontend` conecta Nginx con HAProxy para reenviar `/api`.
- `servicios` conecta HAProxy, los gateways, B, C y el monitor. A accede a las réplicas de B y C a través de HAProxy.
- `postgresql` conecta B, el monitor, `db-init`, los dos nodos PostgreSQL, etcd y el endpoint de escritura `pg-router:5432`.
- `mongodb` conecta C, `mongo-init` y los tres miembros de `rs0`.

El panel permite crear citas individuales o en ráfaga, cambiar su estado,
eliminarlas, filtrar y registrar eventos de auditoría y comprobar la salud
de las réplicas. Los identificadores de nodo se envían en las
respuestas y se guardan en el detalle de cada evento. El catálogo funcional del
frontend está en [`README-ENTREGA.md`](./README-ENTREGA.md). Compose ejecuta
dos instancias de cada módulo en un único host.

## Requisitos

Para ejecutar el sistema completo:

- Docker Engine o Docker Desktop en ejecución.
    
- Docker Compose v2 (`docker compose`).
    
- Bash y `curl` para ejecutar los scripts de prueba.
    

Para ejecutar pruebas del módulo C fuera de Docker:

- Java 17.
    
- Maven 3.9 o posterior.
    
- Una instancia accesible de MongoDB, o las variables de conexión configuradas en `modulo-c/src/main/resources/application.yml`.
    

## Ejecución recomendada con Docker Compose

Desde la raíz del repositorio:

```
docker compose config -q
docker compose up --build -d
```

Compose inicia PostgreSQL y los miembros de MongoDB, ejecuta las tareas de
inicialización y después levanta los módulos de aplicación y el frontend.

Para ver el estado de los servicios:

```
docker compose ps
```

Para seguir los logs:

```
docker compose logs -f gateway-a1 gateway-a2 modulo-b modulo-b2 modulo-c modulo-c2
```

Para detener los contenedores sin eliminar los datos:

```
docker compose down
```

Para detenerlos y borrar también los volúmenes persistentes (reinicio completo de PostgreSQL y MongoDB):

```
docker compose down -v
```

> La primera ejecución puede tardar porque construye las imágenes y descarga PostgreSQL, MongoDB, Nginx, Node.js, Python y Java.

## Comprobación de salud

Ejecuta estas comprobaciones después de que `docker compose ps` muestre los servicios como `healthy`:

```
curl http://localhost:3000/health
curl http://localhost:3000/api/dashboard/health
```

El endpoint del dashboard muestra el estado por nodo, los roles de las bases
y el historial de cambios. La guía de entrega describe cómo habilitar los
controles locales. [Pruebas de resiliencia](README-ENTREGA.md#probar-caídas-desde-el-dashboard)

### Controles de resiliencia en Fedora

En Fedora con SELinux, el etiquetado de contenedores puede bloquear la conexión
de Nginx al socket local del controlador. Para la demostración, se incluye un
override que desactiva el etiquetado SELinux **solo para el contenedor
frontend**. El puerto del panel permanece ligado a `127.0.0.1`.

Desde la raíz del proyecto, recrea el frontend con el override:

```sh
sg docker -c 'docker compose -f docker-compose.yml -f compose.fedora-demo.yml up -d --force-recreate frontend'
```

En otra terminal, inicia el controlador con los permisos del grupo Docker:

```sh
sg docker -c 'python3 monitor/control.py'
```

Deja esa terminal abierta mientras haces las pruebas. Luego pulsa
**Conectar controles** en `http://localhost:3000/#resiliencia`. Puedes verificar
la conexión con:

```sh
curl -i http://localhost:3000/controles/nodos
```

La respuesta esperada es `HTTP 200`. El override es opcional y específico para
esta demostración local; el uso de controles desde el dashboard y sus
consideraciones están detallados en [`README-ENTREGA.md`](./README-ENTREGA.md).

## Prueba automática del flujo completo y persistencia

El script de integración construye y levanta el stack y espera a que sus servicios estén saludables antes de probar:

1. Crear una cita mediante el módulo A.
2. Comprobar que esa cita fue persistida en PostgreSQL (Módulo B).
3. Comprobar que el evento de creación de esa misma cita fue persistido en MongoDB (Módulo C).
4. Cambiar su estado mediante el módulo A.
5. Eliminarla mediante el módulo A.
6. Verificar el rechazo de un payload inválido.

Las comprobaciones usan `psql` mediante `pg-router` y `mongosh` mediante la URI
del Replica Set. Además de validar las respuestas HTTP, demuestran que una
entrada atraviesa el gateway, ambos servicios y ambas bases de datos.
    

Desde la raíz del repositorio:

```
chmod +x test-containers.sh
./test-containers.sh
```

El script deja los contenedores ejecutándose si termina correctamente. Para detenerlos automáticamente al finalizar:

```
./test-containers.sh --down
```

Se puede cambiar la URL del gateway y el tiempo máximo de espera:

```
GATEWAY_URL=http://localhost:8081 WAIT_SECONDS=240 ./test-containers.sh --down
```

Si una prueba falla, el script muestra el estado de Compose y los últimos logs de todos los servicios.

## Uso de la API

Todas las siguientes operaciones se ejecutan contra el gateway en `http://localhost:8081`.

### Crear una cita

```
curl -i -X POST http://localhost:8081/api/citas \
  -H 'Content-Type: application/json' \
  -d '{
    "paciente_id": "PAC-4412",
    "medico_id": "MED-008",
    "fecha_hora": "2026-10-25T10:30:00Z",
    "motivo": "Control general de salud"
  }'
```

La respuesta esperada es `201 Created`. Guarda el valor `data.cita_id` de la respuesta para las siguientes operaciones.

### Cambiar el estado de una cita

Sustituye `CITA_ID` por el identificador obtenido al crear la cita:

```
curl -i -X PATCH http://localhost:8081/api/citas/CITA_ID/estado \
  -H 'Content-Type: application/json' \
  -d '{
    "nuevo_estado": "CONFIRMADA",
    "observacion": "Paciente confirmó por teléfono"
  }'
```

Los estados válidos son `PENDIENTE`, `CONFIRMADA`, `EN_CURSO`, `COMPLETADA` y `CANCELADA`. La respuesta esperada es `200 OK`.

### Eliminar una cita

```
curl -i -X DELETE http://localhost:8081/api/citas/CITA_ID
```

La respuesta esperada es `200 OK`. Una cita en estado `COMPLETADA` o `EN_CURSO` no puede eliminarse y devuelve `409 Conflict`.

Cada operación exitosa se notifica al módulo C para registrar la traza de auditoría. Si la auditoría no está disponible, el gateway registra el error en sus logs, pero no convierte una operación de negocio exitosa en un error.

## Pruebas del módulo C

### Pruebas HTTP contra el contenedor

Con el stack levantado, ejecuta desde la raíz:

```
chmod +x modulo-c/test-api.sh
./modulo-c/test-api.sh http://localhost:3000/api/auditoria
```

Valida el registro de eventos de creación, actualización y eliminación, la consulta de la traza por cita y el rechazo de un payload inválido.

### Pruebas unitarias y de integración Java

Desde `modulo-c`:

```
cd modulo-c
mvn test
cd ..
```

Estas pruebas no requieren levantar el stack completo cuando utilizan mocks. Para construir el módulo sin ejecutar pruebas:

```
cd modulo-c
mvn clean package -DskipTests
cd ..
```

## Ejecución local de un módulo

La opción recomendada es Docker Compose porque configura automáticamente la red y las URLs entre servicios. Para desarrollo aislado:

### Módulo A

Requiere Node.js 20 o posterior:

```
cd modulo-a
npm install
PORT=8080 \
MODULO_B_URL=http://localhost:5000 \
MODULO_C_URL=http://localhost:6000/api/auditoria \
npm start
```

En otra terminal, el gateway queda disponible en `http://localhost:8080` cuando se ejecuta fuera de Docker.

### Módulo B

Requiere Python 3.11 o posterior:

```
cd modulo-b
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
uvicorn app:app --host 0.0.0.0 --port 5000
```

Si PostgreSQL no está disponible, el módulo B utiliza SQLite local como respaldo de desarrollo. Para usar PostgreSQL local, configura `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD` y `DB_NAME`.

### Módulo C

Con Java 17 y MongoDB disponibles:

```
cd modulo-c
mvn spring-boot:run
```

El servicio escucha en el puerto `6001` por defecto. Para conectarlo con el módulo A ejecutado localmente, usa:

```
MODULO_C_URL=http://localhost:6001/api/auditoria
```

## Consultar las bases de datos

### PostgreSQL

```
docker compose run --rm --no-deps db-init psql -d citas_db -c \
  "SELECT cita_id, paciente_id, estado, creado_en FROM citas ORDER BY creado_en DESC;"
```

El comando usa `pg-router:5432`, que dirige la conexión al primario actual.

### MongoDB

```
docker compose exec mongo-1 mongosh \
  "mongodb://mongo-1:27017,mongo-2:27017,mongo-3:27017/medly_audit?replicaSet=rs0" \
  --eval "db.eventos_auditoria.find().sort({timestamp: -1}).pretty()"
```

## Estructura del proyecto

La descripción y decisiones de la arquitectura objetivo están en
[`docs/arquitectura-ha.md`](./docs/arquitectura-ha.md); sus fuentes PlantUML están
en [`docs/diagramas/`](./docs/diagramas/).

```
medly/
├── docker-compose.yml       # Orquestación, red, salud y volúmenes
├── frontend/                # Panel SPA y proxy Nginx hacia el gateway
├── docs/diagramas/          # Diagramas PlantUML de topología y flujos
├── test-containers.sh       # Prueba de integración del stack completo
├── modulo-a/                # Gateway Node.js + Express
├── modulo-b/                # Servicio de dominio FastAPI + PostgreSQL
└── modulo-c/                # Auditoría Spring Boot + MongoDB
    ├── database/init/       # Inicialización y datos semilla de MongoDB
    ├── src/main/            # Aplicación Java
    ├── src/test/            # Pruebas Java
    ├── test-api.sh          # Pruebas HTTP del servicio de auditoría
    └── tests.http           # Colección para REST Client
```
