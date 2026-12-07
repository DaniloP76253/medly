# Resultados de pruebas de carga y resiliencia

## Estado de la ejecución

**No se obtuvieron métricas en esta sesión.** No se deben presentar los campos
pendientes como resultados ni como evidencia de que se cumplieron los objetivos.

Pendientes para ejecutar una campaña reproducible:

- No se encontró un script de k6 ni una herramienta de carga configurada en el
  repositorio.
- El Compose actual no define un proxy Toxiproxy ni una partición de red.
- El Compose define dos instancias de B y C, un primario y una réplica
  PostgreSQL gestionados por Patroni con un etcd, y un Replica Set MongoDB de
  tres miembros. La configuración de failover está presente, pero sus métricas
  no se han medido.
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
| 1a–1c: Caída de aplicación | Se puede inyectar desde el dashboard; falta automatizar | Detener individualmente gateway, B y C y verificar que el balanceador conserve servicio mediante la réplica. |
| 2a: PostgreSQL | Failover configurado; pendiente de ejecutar | Consultar Patroni en `db-relacional` y `db-replica`, detener el primario actual y verificar promoción, endpoint `pg-router:5432` y persistencia. |
| 2b: MongoDB | Failover configurado; pendiente de ejecutar | Consultar `rs.status()` en `mongo-1`, detener el primario y verificar la elección y las auditorías persistidas por el Replica Set. |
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
