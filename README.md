# Medly - Plataforma de gestión de consultas médicas

Medly es una arquitectura de microservicios compuesta por gateways, un servicio de dominio y un servicio de auditoría. PostgreSQL almacena las citas en un clúster Patroni con failover automático; MongoDB distribuye la auditoría en un clúster fragmentado con dos shards replicados.

El resumen de la entrega de frontend y arquitectura HA está en
[`README-ENTREGA.md`](./README-ENTREGA.md).

## Arquitectura y puertos

|**Componente**|**Tecnología**|**Puerto dentro de Docker**|**Puerto en el host**|
|---|---|---|---|
|Frontend - Panel de operaciones|HTML, CSS, JavaScript + Nginx|`80`|`3000`|
|Módulo A - API Gateway|Node.js + Express|`8080`|A través de `8081`|
|Módulo B - Servicio de dominio|Python + FastAPI|`5000`|No publicado|
|Módulo C - Auditoría|Java 17 + Spring Boot|`6001`|No publicado|
|PostgreSQL|PostgreSQL 16 + Patroni + HAProxy|`5432`|No publicado; endpoint interno estable|
|MongoDB|MongoDB sharded cluster + mongos|`27017`|No publicado|

El panel está disponible en `http://localhost:3000`. El gateway permanece disponible para pruebas directas en `http://localhost:8081`. Los puertos internos son los que utilizan los contenedores para comunicarse entre sí.

### Comunicación interna por DNS de Docker

[`docker-compose.yml`](./docker-compose.yml) segmenta el tráfico en cuatro redes
Docker: `frontend`, `servicios`, `postgres` y `mongo`. Los gateways conectan la
red de frontend con la de servicios; B y C solo se conectan a su respectiva red
de datos además de servicios. Dentro de cada red, los componentes se localizan
por su nombre de Compose, no por `localhost`:

- Módulo A llama a Módulo B mediante `http://modulo-b:5000`.
- Módulo A llama a Módulo C mediante `http://modulo-c:6001/api/auditoria`.
- El frontend entrega los archivos estáticos en el puerto `3000` y reenvía las llamadas `/api` al Módulo A por la red privada.
- Módulo B conecta a `db-relacional:5432`, un HAProxy que siempre enruta al
  primario PostgreSQL seleccionado por Patroni.
- Módulo C conecta a los routers `mongos-1:27017` y `mongos-2:27017`; estos
  enrutan las operaciones a los shards MongoDB.

Estas URLs están configuradas en las variables `MODULO_B_URL`, `MODULO_C_URL`,
`DB_HOST` y `MONGODB_URI` del Compose. Las URLs `localhost` documentadas para
el host (`3000` y `8081`) son puntos de acceso externos para desarrollo y
pruebas. Las dos bases de datos no publican puertos; usa `docker compose exec`
para consultarlas.

El panel permite crear citas individuales o en ráfaga, cambiar su estado,
eliminarlas, filtrar y registrar eventos de auditoría y comprobar la salud
individual de los servicios. Los identificadores de nodo se envían en las
respuestas y se guardan en el detalle de cada evento. El catálogo funcional del
frontend está en [`README-ENTREGA.md`](./README-ENTREGA.md). El Compose local
ejecuta dos gateways, un B y un C; las bases de datos sí usan clústeres con
failover PostgreSQL y sharding MongoDB. La arquitectura y sus límites están en
[`docs/arquitectura-ha.md`](./docs/arquitectura-ha.md).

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

Compose inicia etcd, los nodos Patroni y el clúster MongoDB antes de los
módulos. MongoDB inicializa primero el Replica Set de config servers; después
inicia los Replica Sets de los shards, los routers `mongos` y el sharding. Los
scripts de inicialización preparan también la base particionada SQL; al final
se levantan los módulos, gateways y frontend. La primera construcción puede
tomar varios minutos: MongoDB contiene tres config servers, dos shards con tres
miembros cada uno y dos routers `mongos`.

Los scripts `.sh` se mantienen con finales de línea LF mediante
`.gitattributes`, ya que Docker los ejecuta dentro de contenedores Linux incluso
cuando el repositorio se usa desde Windows.

Para ver el estado de los servicios:

```
docker compose ps
```

Para seguir los logs:

```
docker compose logs -f gateway-a1 modulo-b modulo-c pg-1 mongos-1
```

Para detener los contenedores sin eliminar los datos:

```
docker compose down
```

Para detenerlos y borrar también los volúmenes persistentes:

```
docker compose down -v
```

El Compose usa nuevos volúmenes para Patroni y el clúster MongoDB. Los antiguos
volúmenes `pgdata` y `mongo1_data`–`mongo3_data` no se eliminan ni migran
automáticamente; exporta e importa los datos que deban conservarse antes de
cambiar de topología.

> PostgreSQL usa credenciales de demostración en esta configuración. Cámbialas
> antes de desplegar fuera de un entorno local controlado.

## Comprobación de salud

Ejecuta estas comprobaciones después de que `docker compose ps` muestre los servicios como `healthy`:

```
curl http://localhost:3000/health
curl http://localhost:8081/health
curl http://localhost:8081/api/dashboard/health
```

El frontend sirve su comprobación en el puerto `3000`; el gateway informa su nodo en `/health`. El endpoint del dashboard resume también el estado de los módulos B y C y de PostgreSQL y MongoDB.

## Prueba automática del flujo completo y persistencia

El script de integración construye y levanta el stack y espera a que los cinco servicios del flujo de datos estén saludables antes de probar:

1. Crear una cita mediante el módulo A.
2. Comprobar que esa cita fue persistida en PostgreSQL (Módulo B).
3. Comprobar que el evento de creación de esa misma cita fue persistido en MongoDB (Módulo C).
4. Cambiar su estado mediante el módulo A.
5. Eliminarla mediante el módulo A.
6. Verificar el rechazo de un payload inválido.

Las comprobaciones de las bases de datos se realizan con `psql` y `mongosh`
dentro de sus contenedores. Por tanto, además de validar las respuestas HTTP,
demuestran que una entrada atraviesa el gateway, ambos servicios y ambas
bases de datos.
    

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
./modulo-c/test-api.sh
```

El script usa por defecto `http://localhost:6000/api/auditoria` para un Módulo C
ejecutado fuera de Compose. Compose no publica directamente el puerto 6000; para
probar el contenedor, publica ese puerto solo en un perfil de desarrollo o usa
una llamada a través del gateway.

```
./modulo-c/test-api.sh http://localhost:6000/api/auditoria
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
docker compose run --rm -T --no-deps db-init psql -h db-relacional -U postgres -d citas_db -c \
  "SELECT cita_id, paciente_id, estado, creado_en FROM citas ORDER BY creado_en DESC;"
```

El endpoint interno `db-relacional:5432` apunta a HAProxy, que selecciona el
nodo PostgreSQL cuyo endpoint Patroni `/primary` responde correctamente.
Consulta el estado con:

```
docker compose exec pg-1 curl -fsS http://localhost:8008/cluster
```

### MongoDB

```
docker compose exec mongos-1 mongosh \
  "mongodb://localhost:27017/medly_audit" \
  --eval "db.eventos_auditoria.find().sort({timestamp: -1}).limit(100).pretty()"
```

MongoDB no publica puertos para clientes del host; consulta los datos con
`docker compose exec mongos-1 mongosh`. La URI desde otro contenedor de la red
MongoDB es
`mongodb://mongos-1:27017,mongos-2:27017/medly_audit?retryWrites=true&w=majority`.
Los scripts de inicialización crean el Replica Set de configuración, dos shards
con tres miembros cada uno, activan el sharding y particionan
`eventos_auditoria` por `citaId`.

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
    ├── database/init/       # Inicialización del clúster MongoDB y datos semilla
    ├── src/main/            # Aplicación Java
    ├── src/test/            # Pruebas Java
    ├── test-api.sh          # Pruebas HTTP del servicio de auditoría
    └── tests.http           # Colección para REST Client
```
