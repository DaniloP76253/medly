# Segundo entregable — Medly

## 1. Introducción y arquitectura extendida

### 1.1 Propósito del sistema

Medly es una plataforma distribuida para la gestión de consultas médicas. El
sistema permite crear citas, modificar su estado, eliminarlas y conservar una
traza de auditoría de las operaciones realizadas. La solución separa la lógica
transaccional de las citas, almacenada en PostgreSQL, de los eventos de
auditoría, almacenados en MongoDB.

En esta etapa se extiende la arquitectura original para mejorar la
disponibilidad y permitir que el sistema continúe atendiendo solicitudes cuando
una instancia del API Gateway deja de responder. Como objetivo inicial de la
demostración se espera que, ante la caída de uno de los dos gateways, el servicio
permanezca disponible a través de la instancia restante. Los tiempos de
recuperación, la latencia y la tasa de errores se medirán posteriormente mediante
pruebas de carga y fallos controlados.

### 1.2 Arquitectura extendida

La arquitectura extendida incorpora HAProxy como único punto de entrada a la
API. HAProxy distribuye las solicitudes entre dos instancias sin estado del
Módulo A y verifica periódicamente su disponibilidad. Ambos gateways consumen
los mismos servicios internos, por lo que una petición puede ser atendida por
cualquiera de ellos sin depender de información almacenada localmente.

El Módulo B conserva la lógica de negocio y utiliza PostgreSQL para almacenar
las citas médicas. Tres nodos PostgreSQL son gestionados por Patroni, con un
quorum etcd de tres miembros y un HAProxy SQL como endpoint estable. La tabla de
citas se divide mediante particionamiento hash. El Módulo C registra los
eventos de auditoría en MongoDB mediante dos routers `mongos`, dos shards de
tres miembros y un Replica Set de tres miembros para la configuración.

[Ver código PlantUML de la topología extendida](diagramas/arquitectura-simple.puml).

El diagrama representa dos zonas de disponibilidad lógicas para mostrar la
distribución de los componentes. En el entorno de la entrega ambas zonas se
simulan mediante contenedores ejecutados en un mismo computador; no equivalen a
dos centros de datos ni protegen frente a la caída completa del host.

Los componentes de la solución son los siguientes:

| Componente | Tecnología | Responsabilidad |
|---|---|---|
| HAProxy | HAProxy | Punto de entrada, balanceo y detección de gateways caídos. |
| Módulo A | Node.js y Express | Validación, enrutamiento y coordinación de las solicitudes. |
| Módulo B | Python y FastAPI | Reglas de negocio y gestión de citas médicas. |
| PostgreSQL | PostgreSQL 16, Patroni, etcd y HAProxy | Persistencia, elección automática del primario y endpoint estable. |
| Módulo C | Java y Spring Boot | Registro y consulta de eventos de auditoría. |
| MongoDB | MongoDB sharded cluster | Persistencia distribuida y replicada de la auditoría. |
| Docker Compose | Docker | Ejecución y red interna de los contenedores. |

HAProxy publica la API. El endpoint HAProxy de PostgreSQL solo es accesible en
la red interna y los gateways y demás componentes se comunican por nombres de
servicio dentro de las redes Docker segmentadas. El frontend se publica en el
puerto 3000.

## 2. Alta disponibilidad y escalabilidad

La disponibilidad de la capa de entrada se obtiene mediante dos gateways y la
exclusión automática de instancias no saludables. PostgreSQL usa Patroni/etcd y
MongoDB replica cada shard; el sharding MongoDB distribuye la colección de
auditoría entre dos shards.

### 2.1 Balanceo de carga y enrutamiento

#### Tecnología implementada

Se utilizará HAProxy como proxy inverso y balanceador de carga. Los clientes
enviarán todas las solicitudes a una sola dirección y HAProxy seleccionará una
de las dos instancias del API Gateway:

- `gateway-a1`.
- `gateway-a2`.

Cada gateway incluirá un identificador de nodo en la cabecera `X-Node-Id`. Esta
cabecera permitirá verificar durante las pruebas que las solicitudes fueron
atendidas por instancias diferentes.

#### Algoritmo seleccionado

El algoritmo será **Round Robin**. HAProxy enviará cada nueva solicitud al
siguiente gateway disponible de manera alternada.

Round Robin es apropiado porque las instancias ejecutan el mismo código, tienen
recursos equivalentes y no conservan sesiones locales. Las operaciones de la API
presentan un costo similar y cualquier gateway puede atenderlas. Por estas
razones no es necesario incorporar afinidad de sesión ni ponderaciones distintas.
Además, HAProxy reintenta en el nodo alternativo cuando una conexión falla, lo
que evita exponer un error mientras termina la detección del health check.

#### Comprobaciones de salud

HAProxy consultará el endpoint HTTP `/health` de cada gateway. La configuración
inicial propuesta es:

| Parámetro | Valor inicial |
|---|---:|
| Protocolo | HTTP |
| Endpoint | `/health` |
| Intervalo de comprobación | 2 segundos |
| Timeout de conexión | 2 segundos |
| Fallos para retirar un nodo | 3 |
| Éxitos para reincorporarlo | 2 |

Estos valores son parámetros iniciales y podrán modificarse después de las
pruebas. Con tres fallos consecutivos, el tiempo teórico de detección será de
aproximadamente seis segundos, además del tiempo consumido por los timeouts.

### 2.2 Failover automático y replicación

#### Failover de la capa de aplicación

El failover automático se implementará en HAProxy. Cuando un gateway no responda
a las comprobaciones de salud, será marcado como no disponible y retirado del
conjunto de servidores. Las solicitudes nuevas se enviarán exclusivamente al
gateway saludable. Cuando el nodo vuelva a responder de forma estable, HAProxy
lo incorporará nuevamente.

Este mecanismo mantiene disponibles las solicitudes nuevas, pero no garantiza
que una petición que estaba siendo procesada en el instante exacto de la caída
finalice correctamente. El cliente podría recibir un error transitorio y deberá
reintentar la operación cuando corresponda.

#### Replicación de MongoDB

La base de auditoría usa dos shards, cada uno respaldado por un Replica Set de
tres miembros, además de un Replica Set separado de tres config servers. Si un
primario de shard deja de estar disponible, sus miembros restantes realizan una
elección. El Módulo C conecta a los dos routers `mongos` y usa
`retryWrites=true` y `writeConcern=majority`.

`writeConcern=majority` permite considerar confirmada una escritura cuando la
mayoría de los miembros la ha aceptado. Esto reduce el riesgo de perder eventos
confirmados durante una elección, aunque puede aumentar la latencia respecto de
una confirmación realizada únicamente por el primario.

El failover del Replica Set es independiente del failover de los gateways. La
caída de un gateway es resuelta por HAProxy, mientras que la caída del primario
de auditoría es gestionada por MongoDB y su controlador de conexión.

#### Prevención de split-brain

Cada Replica Set MongoDB utiliza la mayoría de votos para elegir un primario. Si
un grupo aislado no reúne la mayoría, no puede mantener o elegir un nodo primario
capaz de confirmar escrituras. En cada conjunto de tres miembros se necesitan al
menos dos miembros comunicados para realizar una elección válida.

### 2.3 Particionamiento y sharding

#### Particionamiento de PostgreSQL

La tabla `citas` se implementará utilizando particionamiento declarativo por
hash sobre `cita_id`, con cuatro particiones iniciales:

- `citas_p0`.
- `citas_p1`.
- `citas_p2`.
- `citas_p3`.

PostgreSQL calculará el hash de `cita_id` y dirigirá cada fila a la partición
correspondiente. Se eligió esta clave porque identifica de forma única cada cita
y sus valores se generan de manera uniforme, lo que ayuda a repartir las filas
sin concentrarlas por médico, paciente o fecha.

La estrategia también permite que las consultas por `cita_id` sean dirigidas a
la partición correspondiente. Las consultas globales, como listar las citas más
recientes, pueden consultar más de una partición; por ello deberán mantenerse
acotadas y paginadas.

El número de particiones no se modificará automáticamente durante esta entrega.
Si el volumen creciera, el reequilibrio requeriría crear una nueva tabla
particionada y migrar los datos de forma controlada. Cuatro particiones son
suficientes para demostrar el concepto sin añadir complejidad innecesaria.

#### Sharding de MongoDB implementado

La colección `eventos_auditoria` se distribuye entre dos shards con la shard key
ranged:

```javascript
{ citaId: 1 }
```

La clave `citaId` permite enrutar las consultas por cita. Se eligió ranged en
vez de hashed para que el índice único compuesto `{ citaId: 1, hashOperacion: 1 }`
comience por la shard key. Los identificadores de cita se generan aleatoriamente,
lo cual ayuda a distribuir las escrituras entre rangos.

MongoDB divide los datos en chunks y puede moverlos entre shards. Las consultas
globales de auditoría pueden involucrar múltiples shards, por lo que deberían
emplear filtros, rangos de fecha y paginación.

La configuración local ejecuta todos los nodos en el mismo host; el sharding
demuestra distribución lógica, no tolerancia a la caída del host. La suficiencia
de esta escala para la entrega debe confirmarse con el profesor.

## 3. Blueprint del informe de pruebas de estrés y caos

Esta sección define cómo ejecutar y documentar las pruebas. Los campos marcados
como **[Completar]** deben reemplazarse con los valores obtenidos; no representan
resultados anticipados. Todas las pruebas deben ejecutarse sobre el mismo equipo
y con la misma versión del código para que la comparación sea válida.

### 3.1 Configuración del entorno

| Elemento | Valor utilizado |
|---|---|
| Equipo y sistema operativo | **[Completar]** |
| Procesador y memoria disponible | **[Completar]** |
| Docker y Docker Compose | **[Completar versiones]** |
| Herramienta de carga | k6 **[Completar versión]** |
| URL probada | `http://localhost:8081` |
| Fecha y hora de ejecución | **[Completar]** |
| Commit o versión del proyecto | **[Completar]** |

Antes de cada escenario se debe levantar el entorno desde un estado conocido:

```sh
docker compose up --build -d
docker compose ps
```

Compose conserva los volúmenes durante un reinicio normal. No uses `-v` para
iniciar pruebas si necesitas conservar citas o auditorías:

```sh
docker compose down
docker compose up --build -d
```

Se propone el siguiente perfil común de carga. Puede reducirse si el equipo no
dispone de recursos suficientes, pero debe mantenerse idéntico en todos los
escenarios comparados:

| Etapa | Duración | Usuarios virtuales |
|---|---:|---:|
| Subida gradual | 30 segundos | 0 a 20 |
| Carga sostenida | 2 minutos | 20 |
| Descenso | 30 segundos | 20 a 0 |

La operación principal será `POST /api/citas`, utilizando identificadores y
fechas variables para evitar conflictos entre solicitudes. Las métricas mínimas
serán solicitudes por segundo, latencia promedio, p95, p99 y tasa de errores.

### 3.2 Escenario 0: línea base

**Comprobación manual previa (4 de diciembre de 2026).** La corrida `manual-1796433670538` envió 10 altas concurrentes por `localhost:3000/api/citas`. Las 10 devolvieron HTTP 201 con identificadores distintos y auditoría confirmada. Una consulta posterior por cada identificador recuperó exactamente un evento. A1 y A2 atendieron cinco solicitudes cada uno, al igual que B1 y B2. La ráfaga terminó en 213 ms y la latencia media por alta fue de 132,3 ms. La medición comprende únicamente las altas. La prueba de carga sostenida con k6 queda pendiente.

**Objetivo:** establecer el comportamiento normal del sistema y comprobar que
HAProxy distribuye solicitudes entre `gateway-a1` y `gateway-a2`.

**Preparación:** verificar que todos los servicios estén saludables y que ambos
gateways aparezcan en ejecución.

**Procedimiento:**

1. Ejecutar el perfil de carga completo sin detener contenedores.
2. Guardar el resumen generado por k6.
3. Realizar varias consultas a `/health` y registrar los valores de
   `X-Node-Id` para demostrar la alternancia.
4. Capturar `docker compose ps` y los logs de HAProxy.

**Resultados:**

| TPS promedio | Latencia promedio | p95 | p99 | Error |
|---:|---:|---:|---:|---:|
| **[Completar]** | **[Completar]** | **[Completar]** | **[Completar]** | **[Completar]** |

**Evidencias:**

- Captura del resumen k6: **[Insertar imagen o enlace]**.
- Captura de los dos identificadores de gateway: **[Insertar imagen]**.
- Observaciones: **[Completar]**.

### 3.3 Escenario 1: caída de un gateway

**Objetivo:** medir si HAProxy retira automáticamente un gateway caído y cuánto
tarda el sistema en continuar operando exclusivamente con el nodo restante.

**Falla inyectada:** durante la etapa de carga sostenida, ejecutar:

```sh
docker stop medly-gateway-a1
```

Para reincorporar el nodo después de la medición:

```sh
docker start medly-gateway-a1
```

**Procedimiento:**

1. Iniciar la carga y anotar la hora exacta de inicio.
2. Detener `gateway-a1` durante la carga sostenida y anotar la hora.
3. Mantener la carga durante al menos 30 segundos adicionales.
4. Registrar cuándo dejan de aparecer errores y cuándo HAProxy marca el nodo
   como no disponible.
5. Iniciar nuevamente el gateway y observar su reincorporación.

**Resultados:**

| TPS promedio | p95 | p99 | Error | RTO observado |
|---:|---:|---:|---:|---:|
| **[Completar]** | **[Completar]** | **[Completar]** | **[Completar]** | **[Completar]** |

**Análisis que debe completar el ejecutor:**

- Cantidad de solicitudes fallidas durante la detección: **[Completar]**.
- Comportamiento de las solicitudes posteriores: **[Completar]**.
- Tiempo de retiro y reincorporación del nodo: **[Completar]**.
- Comparación con la línea base: **[Completar]**.
- Evidencia de k6 y logs HAProxy: **[Insertar imágenes]**.

### 3.4 Escenario 2: caída del primario PostgreSQL

**Objetivo:** comprobar que Patroni promueve un secundario y que el endpoint
`db-relacional` vuelve a aceptar escrituras sin cambiar la configuración de B.

**Preparación:** consultar el clúster e identificar el primario:

```sh
docker compose exec pg-1 curl -fsS http://localhost:8008/cluster
```

Detener únicamente el contenedor que aparezca como líder, mantener la carga
durante la elección y registrar el tiempo hasta recuperar escrituras. Verificar
el nuevo líder con `/cluster` y confirmar los datos por el endpoint estable.
Anotar RTO, errores y datos confirmados para calcular el RPO observado.

### 3.5 Escenario 3: caída del primario MongoDB

**Objetivo:** verificar la elección automática de un nuevo primario y observar
el impacto sobre el registro de auditoría en el shard afectado.

**Preparación:** identificar el primario actual:

```sh
docker compose exec shard1-1 mongosh --quiet --eval "rs.status().members.map(m => ({name:m.name,state:m.stateStr}))"
docker compose exec shard2-1 mongosh --quiet --eval "rs.status().members.map(m => ({name:m.name,state:m.stateStr}))"
```

**Falla inyectada:** detener el contenedor identificado como `PRIMARY`. Por
ejemplo, si el primario es `shard1-1`:

```sh
docker stop medly-shard1-1
```

**Procedimiento:**

1. Iniciar la carga y confirmar que se generan eventos de auditoría.
2. Detener el primario y anotar la hora exacta.
3. Consultar el estado desde uno de los nodos activos hasta observar un nuevo
   `PRIMARY`.
4. Mantener la carga durante 30 segundos y comprobar que vuelven a registrarse
   eventos.
5. Reiniciar el nodo detenido al finalizar.

**Resultados:**

| Tiempo de elección | Solicitudes API fallidas | Auditorías esperadas | Auditorías registradas | Pérdida observada |
|---:|---:|---:|---:|---:|
| **[Completar]** | **[Completar]** | **[Completar]** | **[Completar]** | **[Completar]** |

**Análisis que debe completar el ejecutor:**

- Nuevo nodo primario: **[Completar]**.
- Efecto de `retryWrites` y `writeConcern=majority`: **[Completar]**.
- Errores transitorios observados: **[Completar]**.
- Evidencias del Replica Set antes y después: **[Insertar imágenes]**.

### 3.6 Escenario 4: verificación del particionamiento

**Objetivo:** comprobar que las citas se almacenan en las cuatro particiones de
PostgreSQL. Esta es una verificación funcional, no una prueba de failover.

Después de generar suficientes citas, ejecutar:

```sh
docker compose run --rm -T --no-deps db-init psql -h db-relacional -U postgres -d citas_db -c \
  "SELECT tableoid::regclass AS particion, COUNT(*) AS filas FROM citas GROUP BY tableoid ORDER BY particion;"
```

**Resultados:**

| Partición | Cantidad de filas |
|---|---:|
| `citas_p0` | **[Completar]** |
| `citas_p1` | **[Completar]** |
| `citas_p2` | **[Completar]** |
| `citas_p3` | **[Completar]** |

**Evidencia y análisis:** **[Insertar captura y explicar si la distribución fue
razonablemente uniforme]**.

### 3.7 Resumen comparativo

Esta tabla debe completarse al terminar todos los escenarios:

| Escenario | Falla inyectada | TPS | p95 | p99 | Error | RTO |
|---|---|---:|---:|---:|---:|---:|
| Línea base | Ninguna | **[ ]** | **[ ]** | **[ ]** | **[ ]** | N/A |
| Caída de gateway | `gateway-a1` detenido | **[ ]** | **[ ]** | **[ ]** | **[ ]** | **[ ]** |
| Caída de MongoDB | Primario detenido | **[ ]** | **[ ]** | **[ ]** | **[ ]** | **[ ]** |

### 3.7 Hallazgos y plan de mejora

- Principal cuello de botella observado: **[Completar]**.
- Componente que alcanzó mayor uso de recursos: **[Completar]**.
- Diferencia más relevante respecto de la línea base: **[Completar]**.
- Acción correctiva propuesta: **[Completar]**.
- Limitaciones de la prueba: **[Completar]**.

