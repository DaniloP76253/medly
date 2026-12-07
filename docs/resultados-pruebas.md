# Resultados de pruebas de carga y resiliencia

## Estado de la ejecución

**No se obtuvieron métricas de carga en esta sesión.** No se deben presentar
campos pendientes como resultados ni como evidencia de objetivos de rendimiento.

## Comprobaciones funcionales ejecutadas

Después de borrar los volúmenes del proyecto y reconstruir el Compose el
2026-12-07:

- Todos los servicios de aplicación y bases de datos llegaron a `healthy`;
  frontend y API respondieron HTTP 200 y el dashboard reportó `UP`.
- El flujo CRUD respondió HTTP 201/200/200. La cita creada y su evento de
  auditoría se verificaron en PostgreSQL y MongoDB antes de actualizarla y
  eliminarla.
- Al detener `gateway-a1`, `modulo-b` y `modulo-c` por separado, las solicitudes
  continuaron por `gateway-a2`, `modulo-b2` y `modulo-c2`, respectivamente.
- Al detener el primario PostgreSQL, `pg-router:5432` alcanzó la promoción de
  `db-replica` y la API siguió disponible; `db-relacional` volvió como réplica.
- Al detener el primario MongoDB `mongo-1`, `mongo-2` fue elegido primario, la
  API de auditoría respondió HTTP 200 y `mongo-1` volvió como secundario.
- El monitor persistió y expuso en el dashboard las transiciones observadas
  del primario PostgreSQL, el primario MongoDB y la disponibilidad de `gateway-a1`.

Estas son comprobaciones funcionales, no mediciones de RTO, latencia o tasa de
errores. La matriz conserva esas métricas como pendientes.

Pendientes para ejecutar una campaña reproducible:

- No se encontró un script de k6 ni una herramienta de carga configurada en el
  repositorio.
- El Compose actual no define un proxy Toxiproxy ni una partición de red.
- El Compose define dos instancias de B y C, un primario y una réplica
  PostgreSQL gestionados por Patroni con un etcd, y un Replica Set MongoDB de
  tres miembros. Los failovers funcionales se probaron; faltan métricas.
- No hay resultados medidos de TPS, latencias p95/p99, errores HTTP 5xx, RTO,
  RPO, CPU/RAM ni integridad bajo carga.

Por estas razones, los resultados abajo se dejan **pendientes**. Los porcentajes
y tiempos indicados en la plantilla del informe son objetivos esperados, no
mediciones.

## Matriz comparativa para completar

| Escenario | Falla/carga | TPS | Latencia prom. / p95 / p99 (ms) | HTTP 5xx (%) | RTO | RPO / integridad | CPU / RAM |
|---|---|---:|---:|---:|---:|---|---|
| 0: Línea base | Operación normal | Pendiente | Pendiente | Pendiente | N/A | Pendiente | Pendiente |
| 1a: Gateway | Detener `gateway-a1` | Pendiente | Pendiente | Pendiente | Pendiente | Sin pérdida, pendiente | Pendiente |
| 1b: Módulo B | Detener `modulo-b` | Pendiente | Pendiente | Pendiente | Pendiente | Sin pérdida, pendiente | Pendiente |
| 1c: Módulo C | Detener `modulo-c` | Pendiente | Pendiente | Pendiente | Pendiente | Sin pérdida, pendiente | Pendiente |
| 2a: PostgreSQL | Detener el primario Patroni | Pendiente | Pendiente | Pendiente | Pendiente | Objetivo RPO 0, pendiente | Pendiente |
| 2b: MongoDB | Detener el primario de `rs0` | Pendiente | Pendiente | Pendiente | Pendiente | Objetivo RPO 0, pendiente | Pendiente |
| 3: Red | Añadir latencia, pérdida y desconexión con Toxiproxy | Pendiente | Pendiente | Pendiente | Pendiente | Pendiente | Pendiente |
| 4: Escrituras | Sobrecarga concurrente de creación de citas | Pendiente | Pendiente | Pendiente | N/A | Integridad pendiente | Pendiente |
| 5: Escalamiento | Rampa progresiva hasta 300 VUs | Pendiente | Pendiente | Pendiente | N/A | Integridad pendiente | Pendiente |

## Viabilidad con la configuración actual

| Escenario | Estado | Motivo / requisito para ejecutarlo |
|---|---|---|
| 0: Línea Base | Pendiente de automatizar y ejecutar | Usar k6 contra `http://localhost:8081` y guardar TPS, latencias, HTTP 5xx y `docker stats`. |
| 1a–1c: Caída de aplicación | Prueba manual pasada; falta automatizar | Los tres servicios se detuvieron individualmente y el tráfico pasó a la réplica; convertirlo en prueba repetible y medir RTO/HTTP 5xx. |
| 2a: PostgreSQL | Failover manual pasado; faltan métricas | Se promovió `db-replica`, `pg-router:5432` siguió atendiendo y el primario anterior volvió como réplica. |
| 2b: MongoDB | Failover manual pasado; faltan métricas | Se promovió `mongo-2`, la API de auditoría siguió disponible y `mongo-1` volvió como secundario. |
| 3: Red | No soportado tal cual | Añadir/configurar Toxiproxy y enrutar por él los enlaces que se quieran degradar o particionar. |
| 4–5: Escrituras y escalamiento | Pendiente de automatizar | Añadir escenarios k6 de sobrecarga y rampa progresiva; registrar integridad, percentiles y recursos del host. |

## Procedimiento para obtener resultados reales

1. Instalar/iniciar Docker Engine y Docker Compose v2, e instalar k6.
2. Registrar sistema operativo, CPU, memoria, versiones de Docker/Compose/k6,
   commit probado y fecha/hora.
3. Levantar el entorno con `docker compose up --build -d` y confirmar los
   estados con `docker compose ps`.
4. Usar los mismos datos, duración y host en escenarios comparables. La sección
   3.1 de [`segundo-entregable.md`](./segundo-entregable.md) propone 30 s de
   subida, 2 min sostenidos y 30 s de descenso; registrar cualquier cambio de
   perfil y el máximo de usuarios virtuales.
5. Guardar la salida completa de k6 y los logs/estados de Docker. Usar `docker
   stats` para CPU/RAM, inyectar una sola falla por ejecución y anotar su hora.
6. Completar la matriz solo con esos resultados. Definir RTO como el tiempo
   hasta recuperar respuestas exitosas sostenidas; para integridad/RPO, comparar
   las escrituras confirmadas con las filas y eventos realmente persistidos.

**Precaución:** no usar `docker compose down -v` para preparar pruebas salvo que
se quiera borrar intencionalmente la información persistida en los volúmenes.
