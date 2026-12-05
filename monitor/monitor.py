"""Observador único. Las transiciones se conservan en el volumen monitor_data."""
import csv
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.request import urlopen


def leer(url):
    try:
        with urlopen(url, timeout=2) as respuesta:
            return respuesta.read().decode()
    except HTTPException as error:
        raise OSError("Respuesta HTTP interrumpida") from error


NODOS = {
    "gateway-a1": ("gateway", "Gateway A1", "gateway-a1", "gateway-a1"),
    "gateway-a2": ("gateway", "Gateway A2", "gateway-a2", "gateway-a2"),
    "b1": ("modulo-b", "Dominio B1", "dominio-b1", "modulo-b"),
    "b2": ("modulo-b", "Dominio B2", "dominio-b2", "modulo-b2"),
    "c1": ("modulo-c", "Auditoría C1", "auditoria-c1", "modulo-c"),
    "c2": ("modulo-c", "Auditoría C2", "auditoria-c2", "modulo-c2"),
}
POSTGRES = ("db-relacional", "db-replica")
MONGO = ("mongo-1", "mongo-2", "mongo-3")
archivo = Path("/data/historial.json")
historial = {"ultimo": {}, "eventos": []}
snapshot = None


def observar(clave, valor, ahora, tipo="availability"):
    if valor == "UNKNOWN":
        return
    previo = historial["ultimo"].get(clave)
    if previo == valor:
        return
    if previo is not None:
        historial["eventos"].insert(0, dict(node=clave, previous=previo, current=valor, timestamp=ahora, kind=tipo))
        del historial["eventos"][100:]
    historial["ultimo"][clave] = valor


def consultar_aplicaciones():
    estados = {}
    try:
        for fila in csv.DictReader(leer("http://haproxy:8404/stats;csv").splitlines()):
            if fila["svname"] in NODOS and fila["status"]:
                estados[fila["svname"]] = "UP" if fila["status"].startswith("UP") else "DOWN"
    except (OSError, ValueError, KeyError):
        pass
    return [dict(service=s, name=n, nodeId=i, composeService=c, status=estados.get(k, "UNKNOWN"))
            for k, (s, n, i, c) in NODOS.items()]


def consultar_postgres(nodo):
    estado = dict(name=nodo, composeService=nodo, engine="PostgreSQL", role="UNKNOWN", status="UNKNOWN")
    try:
        patroni = json.loads(leer(f"http://{nodo}:8008/patroni"))
        if patroni["state"] == "running":
            estado["status"] = "UP"
            if patroni["role"] == "replica":
                estado["role"] = "SECONDARY"
                estado["synchronous"] = patroni.get("sync_standby") is True
            elif patroni["role"] in ("primary", "master"):
                leer(f"http://{nodo}:8008/primary")
                estado["role"] = "PRIMARY"
        elif patroni["state"] in ("stopped", "crashed", "start failed"):
            estado["status"] = "DOWN"
    except HTTPError:
        pass
    except OSError:
        estado["status"] = "DOWN"
    except (ValueError, TypeError, KeyError):
        pass
    return estado


def consultar_mongo():
    try:
        miembros = {n["name"]: n for n in json.loads(leer("http://haproxy:6001/api/auditoria/topologia"))}
    except (OSError, ValueError, TypeError, KeyError):
        miembros = {}
    nodos = []
    for nodo in MONGO:
        nombre = f"{nodo}:27017"
        estado = miembros.get(nombre, {})
        nodos.append(dict(name=nombre, composeService=nodo, engine="MongoDB",
                          role=estado.get("role", "UNKNOWN"), status=estado.get("status", "UNKNOWN")))
    return nodos


def muestreo():
    global snapshot
    with ThreadPoolExecutor(max_workers=4) as tareas:
        aplicaciones = tareas.submit(consultar_aplicaciones)
        auditoria = tareas.submit(consultar_mongo)
        pg = list(tareas.map(consultar_postgres, POSTGRES))
        nodos, mongo = aplicaciones.result(), auditoria.result()
    bases = [*pg, *mongo]
    ahora = datetime.now(timezone.utc).isoformat()
    antes = historial["ultimo"].copy()
    for nodo in nodos:
        observar(nodo["nodeId"], nodo["status"], ahora)
    for miembro in bases:
        observar(miembro["composeService"], miembro["status"], ahora)
    for motor, miembros in (("PostgreSQL", pg), ("MongoDB", mongo)):
        primarios = [n["name"] for n in miembros if n["status"] == "UP" and n["role"] == "PRIMARY"]
        if len(primarios) == 1:
            observar(f"Primario {motor}", primarios[0], ahora, "failover")
    if antes != historial["ultimo"]:
        temporal = archivo.with_suffix(".tmp")
        temporal.write_text(json.dumps(historial))
        os.replace(temporal, archivo)
    saludable = (all(item["status"] == "UP" for item in nodos + bases)
                 and all(sum(n["role"] == "PRIMARY" for n in miembros) == 1 for miembros in (pg, mongo)))
    gateways_caidos = all(n["status"] == "DOWN" for n in nodos if n["service"] == "gateway")
    status = "DOWN" if gateways_caidos else "UP" if saludable else "DEGRADED"
    snapshot = json.dumps(dict(status=status,
                               data=dict(nodes=nodos, databases=bases, sampledAt=ahora,
                                         failoverEvents=historial["eventos"]))).encode()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/health" or snapshot is None:
            self.send_error(503)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(snapshot)


if __name__ == "__main__":
    if archivo.exists():
        historial = json.loads(archivo.read_text())
    servidor = ThreadingHTTPServer(("", 8090), Handler)
    Thread(target=servidor.serve_forever, daemon=True).start()
    while True:
        muestreo()
        time.sleep(2)
