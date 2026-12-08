# Resultados de pruebas de carga y resiliencia

## Campaña del 8 de diciembre de 2026

Mediciones en una copia aislada de Compose del commit `b02d82b`, con datos sintéticos y redes y volúmenes propios. Equipo con Windows 11, AMD Ryzen 7 7730U, Docker Desktop 29.1.3, Compose 2.40.3 y un motor Linux con 16 CPU lógicas y 7,46 GiB de RAM. Generador [`tests/medir_medly.py`](../tests/medir_medly.py) ejecutado con Python 3.13.1 contra `http://127.0.0.1:18081`. Una corrida válida por escenario.

| Escenario | Solicitudes | TPS de altas | p95 / p99 (ms) | 5xx (%) | Detección / RTO (s) | Citas / auditorías faltantes | CPU / RAM (% / MiB) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Línea base | 1676 | 39,83 | 119,0 / 193,8 | 0,00 | N/A | 0 / 0 | 140,3 / 287 |
| Caída de A1 | 1308 | 31,01 | 116,1 / 2068,2 | 0,31 | 11,95 / 3,10 | 0 / 0 | 115,2 / 292 |
| Caída de B1 | 1273 | 30,04 | 112,4 / 2763,7 | 0,79 | 13,67 / 12,49 | 0 / 0 | 143,7 / 306 |
| Caída de C1 | 1388 | 33,02 | 107,6 / 2753,7 | 0,00 | 12,46 / 2,42 | 0 / 0 | 154,9 / 310 |
| Failover PostgreSQL | 2928 | 22,85 | 94,4 / 134,5 | 41,46 | 1,68 / 32,37 | 0 / 0 | 145,6 / 410 |
| Failover MongoDB | 1672 | 39,81 | 110,0 / 180,3 | 0,00 | 3,53 / 1,13 | 0 / 0 | 119,4 / 305 |
| Aislamiento B1 ↔ PostgreSQL | 1656 | 33,43 | 128,6 / 191,7 | 15,16 | 7,32 / 10,18 | 0 / 0 | 130,4 / 349 |
| Sobrecarga de escrituras | 3711 | 104,95 | 992,4 / 1484,4 | 0,00 | N/A | 0 / 0 | 187,2 / 398 |
| Rampa de usuarios | 8659 | 28,51 | 1049,8 / 2195,0 | 0,03 | N/A | 0 / 0 | 232,1 / 393 |

## Método

- La línea base y las seis pruebas de falla usan 8 usuarios, con ventanas de 42 s y un intervalo mínimo de 200 ms por usuario. Se amplió PostgreSQL a 75 s tras una primera corrida que mostró la promoción pero terminó antes de confirmar cinco sondas exitosas. Las cinco caídas detienen un contenedor con `docker stop -t 0` alrededor del segundo 8. La prueba de red desconecta B1 de la red PostgreSQL en el mismo punto y conserva su enlace con el balanceador.
- La sobrecarga usa 48 usuarios sin pausa durante 35 s. La rampa usa etapas de 15 s con 10, 30, 60 y 100 usuarios y pausas mínimas de 150 ms por usuario. El perfil mixto combina altas con lecturas de citas y auditoría filtrada.
- TPS cuenta altas HTTP 201 durante la ventana de carga. p95 y p99 son percentiles de rango más próximo de todas las solicitudes de carga. El porcentaje de 5xx usa todas las solicitudes como denominador. Las sondas de recuperación son independientes del cálculo de TPS y latencia.
- El tiempo de detección va desde el envío de la orden hasta la primera observación del nodo caído en el monitor. El RTO observado va desde el envío de la orden hasta la primera de cinco sondas consecutivas con HTTP 201 y auditoría confirmada. Solo se cuentan sondas iniciadas después de completarse la orden de falla. La cadencia nominal de las sondas es de 1 s. Una detección posterior al RTO es posible si otra réplica sigue atendiendo.
- Tras restaurar cada nodo y verificar el estado del clúster, se cruzan los identificadores de las altas HTTP 201, incluidas las sondas, contra las filas de PostgreSQL y los eventos de creación de MongoDB. Las auditorías faltantes incluyen altas cuya auditoría quedó sin confirmación.
- CPU y RAM son picos de `docker stats --no-stream` por contenedor. Los dos máximos de un escenario pueden corresponder a contenedores distintos. Un 100 % de CPU equivale al uso de un núcleo.

## Lectura de los resultados

- En la línea base, los gateways atendieron `gateway-a1` 838, `gateway-a2` 838 solicitudes y las réplicas de dominio atendieron `dominio-b1` 838, `dominio-b2` 838.
- El monitor observó la promoción PostgreSQL en 26,23 s desde la orden sobre `db-replica` y la elección de MongoDB en 1,82 s desde la orden sobre `mongo-1`. La tabla mide el retorno de las altas con auditoría, que puede suceder en otro momento.
- El aislamiento de B1 registró 15,16 % de HTTP 5xx. El monitor observó la apertura del circuito de dominio durante esta partición parcial.
- Con 48 usuarios dedicados a escritura se alcanzaron 104,95 altas/s y un p95 de 992,4 ms. En la mezcla, el caudal se estabilizó alrededor de 166 solicitudes/s entre 30 y 100 usuarios mientras crecía la latencia. La fase de 100 usuarios registró los primeros 5xx de la rampa.
- La verificación encontró 0 citas faltantes entre 16110 altas confirmadas y 0 auditorías faltantes entre 16104 auditorías confirmadas. En total, 0 altas HTTP 201 quedaron sin evento de creación y se observaron 13 citas persistidas que el cliente de prueba no recibió como HTTP 201. Eventos duplicados asociados a las altas: 0.

## Rampa de usuarios

| Usuarios | Solicitudes/s | TPS de altas | p95 (ms) | p99 (ms) | 5xx (%) |
|---:|---:|---:|---:|---:|---:|
| 10 | 66,41 | 13,32 | 78,5 | 139,9 | 0,00 |
| 30 | 165,31 | 33,02 | 321,0 | 422,4 | 0,00 |
| 60 | 167,09 | 33,92 | 1012,2 | 1702,7 | 0,00 |
| 100 | 165,58 | 33,40 | 1967,0 | 2477,8 | 0,12 |

## Recursos y respuestas por escenario

| Escenario | Respuestas HTTP / transporte | CPU máxima | RAM máxima | Muestras de recursos |
|---|---|---|---|---:|
| Línea base | 201 × 1676 | 140,3 % · `modulo-c` | 287 MiB · `mongo-2` | 10 |
| Caída de A1 | 201 × 1304, 502 × 4 | 115,2 % · `gateway-a2` | 292 MiB · `mongo-3` | 10 |
| Caída de B1 | 201 × 1263, 503 × 10 | 143,7 % · `mongo-1` | 306 MiB · `mongo-3` | 10 |
| Caída de C1 | 201 × 1388 | 154,9 % · `mongo-1` | 310 MiB · `mongo-2` | 10 |
| Failover PostgreSQL | 201 × 1714, 500 × 11, 503 × 1203 | 145,6 % · `mongo-3` | 410 MiB · `mongo-1` | 18 |
| Failover MongoDB | 201 × 1672 | 119,4 % · `mongo-3` | 305 MiB · `mongo-3` | 10 |
| Aislamiento B1 ↔ PostgreSQL | 201 × 1405, 500 × 58, 503 × 193 | 130,4 % · `mongo-2` | 349 MiB · `mongo-1` | 10 |
| Sobrecarga de escrituras | 201 × 3711 | 187,2 % · `gateway-a1` | 398 MiB · `mongo-1` | 8 |
| Rampa de usuarios | 200 × 6912, 201 × 1744, 503 × 3 | 232,1 % · `modulo-c2` | 393 MiB · `mongo-1` | 15 |

El generador guarda un JSON por escenario con las solicitudes individuales, las sondas, las observaciones de salud y los recursos de cada contenedor.

## Repetir la campaña

Desde la raíz del repositorio, con los puertos 18081 y 13000 libres:

```sh
python tests/medir_medly.py --preparar medly-mediciones-repeticion compose-mediciones.local.yml http://127.0.0.1:18081 evidencia-medly
docker compose -p medly-mediciones-repeticion -f docker-compose.yml -f compose-mediciones.local.yml stop
```

El comando genera el override de Compose para aislar los nombres, puertos y volúmenes y espera a que el sistema esté saludable antes de medir.

## Comprobaciones previas del 7 de diciembre

El equipo verificó el flujo CRUD y la persistencia en ambas bases, la continuidad ante la caída de una instancia de A, B o C, la elección de nuevos primarios de PostgreSQL y MongoDB, y el registro de las transiciones en el monitor. Las cifras de este documento corresponden a la campaña del 8 de diciembre.

## Repetición con el cargador conectado

Windows confirmó alimentación externa antes de la corrida del 8 de diciembre de 2026, con el plan Equilibrado activo y batería al 46 %. El estado de alimentación de la primera corrida no quedó registrado. Se repitieron los nueve escenarios con los mismos perfiles y duraciones en una copia aislada con volúmenes nuevos. La comparación describe dos corridas del mismo equipo.

La sobrecarga pasó de 104,95 a 158,33 altas/s y la carga mixta con 100 usuarios pasó de 165,58 a 223,12 solicitudes/s. El p99 de la rampa superó 1.500 ms por primera vez a 100 usuarios, frente a 60 en la primera corrida. El rendimiento mejoró y la integridad bajo la caída de C1 empeoró. El gateway respondió HTTP 201 en todas las altas de ese escenario, avisó que la auditoría quedaba sin confirmar en 112 casos y una consulta posterior a MongoDB confirmó que seguían faltando 101 eventos. Se mantuvo la tabla anterior porque esta regresión impide considerar la segunda campaña una mejora global.

Solicitudes de carga: 28.218. Se verificaron 18.323 altas HTTP 201 incluyendo las sondas. Faltaron 0 citas, 0 auditorías confirmadas y 101 eventos de creación entre todas las altas HTTP 201. Se detectaron 9 citas persistidas sin HTTP 201 recibido por el cliente.

| Escenario | Solicitudes | TPS de altas | p95 / p99 (ms) | 5xx (%) | Detección / RTO (s) | Citas / auditorías faltantes | CPU / RAM (% / MiB) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Línea base | 1680 | 39,98 | 56,2 / 88,0 | 0,00 | N/A | 0 / 0 | 81,9 / 255 |
| Caída de A1 | 1316 | 31,32 | 69,6 / 2.029,4 | 0,00 | 11,87 / 3,11 | 0 / 0 | 68,5 / 253 |
| Caída de B1 | 1267 | 29,98 | 65,7 / 2.732,2 | 0,63 | 12,66 / 1,10 | 0 / 0 | 79,1 / 276 |
| Caída de C1 | 1286 | 30,61 | 59,6 / 2.730,2 | 0,00 | 12,21 / 15,53 | 0 / 101 | 77,1 / 194 |
| Failover PostgreSQL | 2952 | 23,23 | 49,2 / 69,8 | 40,99 | 1,23 / 32,31 | 0 / 0 | 86,3 / 223 |
| Failover MongoDB | 1640 | 39,05 | 64,2 / 110,6 | 0,00 | 3,73 / 1,09 | 0 / 0 | 77,5 / 282 |
| Aislamiento B1 ↔ PostgreSQL | 1663 | 33,61 | 60,6 / 103,2 | 15,09 | 7,92 / 10,45 | 0 / 0 | 92,6 / 370 |
| Sobrecarga de escrituras | 5581 | 158,33 | 693,5 / 1.030,4 | 0,00 | N/A | 0 / 0 | 188,8 / 381 |
| Rampa de usuarios | 10833 | 35,55 | 854,1 / 1.589,2 | 0,02 | N/A | 0 / 0 | 149,3 / 427 |

### Comparación de la rampa

| Usuarios | Solicitudes/s antes → con cargador | p95 (ms) antes → con cargador | p99 (ms) antes → con cargador | 5xx (%) antes → con cargador |
|---:|---:|---:|---:|---:|
| 10 | 66,41 → 66,59 | 78,5 → 57,5 | 139,9 → 121,6 | 0,00 → 0,00 |
| 30 | 165,31 → 192,94 | 321,0 → 183,9 | 422,4 → 290,0 | 0,00 → 0,00 |
| 60 | 167,09 → 222,47 | 1.012,2 → 626,7 | 1.702,7 → 960,6 | 0,00 → 0,00 |
| 100 | 165,58 → 223,12 | 1.967,0 → 1.249,8 | 2.477,8 → 2.381,4 | 0,12 → 0,06 |

El monitor observó la promoción de PostgreSQL en 27,29 s tras detener `db-relacional` y la elección de MongoDB en 1,63 s tras detener `mongo-1`. Las comparaciones de RTO usan el mismo criterio de cinco sondas.

## Repeticiones de la caída de C1

Se repitió solo la caída de C1 tres veces en el mismo Compose aislado, con el cargador conectado. Cada corrida usó 8 usuarios durante 42 s y detuvo C1 alrededor del segundo 8. Se restauró C1 entre corridas. Los conteos incluyen las sondas de recuperación.

| Corrida | Altas HTTP 201 | Auditorías sin confirmar en la respuesta | Citas faltantes | Eventos de creación faltantes tras verificar MongoDB | RTO (s) |
|---|---:|---:|---:|---:|---:|
| Original con cargador | 1.322 | 112 | 0 | 101 | 15,53 |
| Repetición 1 | 1.286 | 13 | 0 | 0 | 9,37 |
| Repetición 2 | 1.287 | 9 | 0 | 0 | 6,38 |
| Repetición 3 | 1.305 | 11 | 0 | 0 | 10,99 |

Las tres repeticiones terminaron con las 3.878 citas y sus eventos de creación persistidos. Una consulta adicional localizó los 33 eventos que habían quedado sin confirmar en la respuesta de las repeticiones. La misma consulta confirmó que los 101 eventos de la corrida original seguían faltando.

El monitor observó el circuito de auditoría abierto en la corrida original. En las tres repeticiones hubo cero observaciones de apertura. Queda por identificar qué disparó la apertura original.

## Archivos para la presentación

Los archivos corresponden a la primera campaña del 8 de diciembre, la misma que muestra la matriz de la presentación.

- La rampa tiene una fila por nivel de usuarios. Incluye caudal total de lecturas y escrituras, TPS de altas HTTP 201, latencias p95 y p99, y conteo y porcentaje de respuestas HTTP 5xx. [CSV de la rampa de usuarios](evidencia-pruebas/rampa-usuarios.csv)
- El registro de failover usa la orden de falla como segundo cero. La detección y el cambio de primario provienen del monitor. El RTO se calcula con las sondas de escritura y auditoría. [CSV de detección, promoción y recuperación](evidencia-pruebas/failover-mediciones.csv)
- La captura muestra el historial persistido en el panel de Medly. La entrada de PostgreSQL registra el cambio de `db-replica` a `db-relacional` a las 14:01:38 de Santiago. [Captura del historial de eventos](evidencia-pruebas/historial-failover-postgresql.png)
