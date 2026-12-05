# Resultados de pruebas de carga y resiliencia

## Estado de la ejecución

**No se obtuvieron métricas en esta sesión.** No se deben presentar los campos
pendientes como resultados ni como evidencia de que se cumplieron los objetivos.

Bloqueos comprobados en el entorno:

- `docker` y `docker.exe` no están disponibles en `PATH`.
- WSL no está instalado; por tanto, tampoco hay un entorno Linux alternativo
  desde el que ejecutar Docker Compose o los scripts `.sh`.
- No se encontró un script de k6 ni una herramienta de carga configurada en el
  repositorio.
- El Compose actual no define un proxy Toxiproxy ni una partición de red.
- El Compose define tres nodos PostgreSQL gestionados por Patroni, quorum etcd
  y HAProxy en `db-relacional`; el failover está configurado, pero no se pudo
  ejecutar ni medir en esta sesión.
- MongoDB define tres config servers, dos shards con tres miembros cada uno y
  dos routers `mongos`. La inicialización y elección automática están
  configuradas, pero no se pudieron ejecutar ni medir en esta sesión.
- Hay dos gateways, pero solo una instancia de `modulo-b`; detenerla no prueba
  failover de ese módulo y puede interrumpir todas las operaciones que dependan
  de él.

Por estas razones, los resultados abajo se dejan **pendientes**. Los porcentajes
y tiempos indicados en la plantilla del informe son objetivos esperados, no
mediciones.

## Matriz comparativa para completar

| Escenario ejecutado | Estado / falla inyectada | TPS promedio | Latencia p95 (ms) | Latencia p99 (ms) | Tasa de error (%) | RTO observado | RPO / integridad |
|---|---|---:|---:|---:|---:|---:|---|
| Escenario 0: Línea Base | Operación normal, sin fallos | Pendiente | Pendiente | Pendiente | Pendiente (objetivo: 0.0%) | N/A | Pendiente de verificación (objetivo: 100% íntegro) |
| Escenario 1: Caída Nodos App | Detener Gateway A1 y Módulo B1 | Pendiente | Pendiente | Pendiente | Pendiente (objetivo: <1.5%) | Pendiente (objetivo: ≤6 s) | Pendiente de verificación (objetivo: sin pérdida) |
| Escenario 2a: Fallo BD Relacional | Detener el primario Patroni | Configurado, pendiente de ejecutar | Pendiente | Pendiente | No medido (objetivo: <2.0%) | No medido (objetivo: ≤10 s) | No medido (objetivo: RPO = 0) |
| Escenario 2b: Fallo BD NoSQL | Detener un primario de shard | Configurado, pendiente de ejecutar | Pendiente | Pendiente | Pendiente (objetivo: <1.0%) | Pendiente (objetivo: ≤6 s) | Pendiente de verificación (objetivo: RPO = 0) |
| Escenario 3: Degradación de Red | +400 ms y partición con Toxiproxy | No ejecutable con el Compose actual | No ejecutable | No ejecutable | No medido | No medido (objetivo: <2 s) | No medido (objetivo: sin split-brain) |
| Escenario 4: Estrés Progresivo | Rampa hasta 300 VUs concurrentes | Pendiente | Pendiente | Pendiente | Pendiente | N/A | Pendiente de verificación (objetivo: particiones OK) |

## Viabilidad con la configuración actual

| Escenario | Estado | Motivo / requisito para ejecutarlo |
|---|---|---|
| 0: Línea Base | Posible cuando Docker y una herramienta de carga estén disponibles | Levantar el Compose y ejecutar el mismo perfil de k6 contra `http://localhost:8081`. |
| 1: Caída Nodos App | Parcial | `gateway-a1` se puede detener, pero `modulo-b` no tiene instancia redundante en el Compose. Detenerla no permite medir failover hacia un `modulo-b` alternativo. |
| 2a: Fallo BD Relacional | Configurado, requiere Docker para validarse | Consultar `docker compose exec pg-1 curl -fsS http://localhost:8008/cluster`, detener el líder actual y verificar promoción, endpoint estable y datos. |
| 2b: Fallo BD NoSQL | Configurado, requiere Docker y k6 para validarse | Consultar `rs.status()` en ambos shards, detener un PRIMARY y verificar la elección y las auditorías persistidas por `mongos`. |
| 3: Degradación de Red | No soportado tal cual | Añadir/configurar Toxiproxy y enrutar por él los enlaces que se quieran degradar o particionar. |
| 4: Estrés Progresivo | Posible cuando Docker, k6 y recursos estén disponibles | Ejecutar una rampa hasta 300 VUs; anotar límites de CPU/memoria del host para que el resultado sea interpretable. |

## Procedimiento para obtener resultados reales

1. Instalar/iniciar Docker Engine y Docker Compose v2, e instalar k6.
2. Registrar sistema operativo, CPU, memoria, versiones de Docker/Compose/k6,
   commit probado y fecha/hora.
3. Levantar el entorno con `docker compose up --build -d` y confirmar los
   estados con `docker compose ps`.
4. Usar el mismo script, datos de prueba, duración y host para todos los
   escenarios comparables. La sección 3.1 de
   [`segundo-entregable.md`](./segundo-entregable.md) propone 30 s de subida,
   2 min sostenidos y 30 s de descenso; ajustarlo a 300 VUs solo para el
   escenario de estrés y registrar ese cambio.
5. Guardar la salida completa de k6 y los logs/estados de Docker de cada prueba.
   Inyectar una sola falla por ejecución y anotar la hora exacta.
6. Completar la matriz solo con esos resultados. Definir el RTO como el tiempo
   entre inyectar la falla y recuperar respuestas exitosas sostenidas; para
   integridad/RPO, comparar las escrituras confirmadas antes y durante la falla
   contra las filas/eventos realmente persistidos.

**Precaución:** no usar `docker compose down -v` para preparar pruebas salvo que
se quiera borrar intencionalmente la información persistida en los volúmenes.
