"""Observador único. Las transiciones se conservan en el volumen monitor_data."""
import csv
import json
import os
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.request import urlopen


def leer(path):
    with urlopen("http://haproxy:" + path, timeout=2) as respuesta:
        return respuesta.read().decode()


NODOS = {
    "gateway-a1": ("gateway", "Gateway A1", "gateway-a1"),
    "gateway-a2": ("gateway", "Gateway A2", "gateway-a2"),
    "b1": ("modulo-b", "Dominio B1", "dominio-b1"),
    "b2": ("modulo-b", "Dominio B2", "dominio-b2"),
    "c1": ("modulo-c", "Auditoría C1", "auditoria-c1"),
    "c2": ("modulo-c", "Auditoría C2", "auditoria-c2"),
}
archivo = Path("/data/historial.json")
historial = json.loads(archivo.read_text()) if archivo.exists() else {"ultimo": {}, "eventos": []}
snapshot = None


def observar(clave, valor, ahora):
    if valor == "UNKNOWN":
        return
    previo = historial["ultimo"].get(clave)
    if previo == valor:
        return
    if previo is not None:
        historial["eventos"].insert(0, dict(node=clave, previous=previo, current=valor, timestamp=ahora))
        del historial["eventos"][100:]
    historial["ultimo"][clave] = valor


def muestreo():
    global snapshot
    estados = {}
    try:
        for fila in csv.DictReader(leer("8404/stats;csv").splitlines()):
            if fila["svname"] in NODOS:
                estados[fila["svname"]] = "UP" if fila["status"].startswith("UP") else "DOWN"
    except (OSError, ValueError, KeyError):
        pass
    nodos = [dict(service=s, name=n, nodeId=i, status=estados.get(k, "UNKNOWN"))
             for k, (s, n, i) in NODOS.items()]
    try:
        pg = json.loads(leer("5000/health"))["database"]
    except (OSError, ValueError, KeyError):
        pg = dict(name="PostgreSQL", role="UNKNOWN", status="UNKNOWN")
    try:
        mongo = json.loads(leer("6001/api/auditoria/topologia"))
    except (OSError, ValueError):
        mongo = [dict(name="MongoDB", role="UNKNOWN", status="UNKNOWN")]
    ahora = datetime.now(timezone.utc).isoformat()
    antes = historial["ultimo"].copy()
    for nodo in nodos:
        observar(nodo["nodeId"], nodo["status"], ahora)
    for miembro in mongo:
        if miembro["role"] == "PRIMARY":
            observar("Primario MongoDB", miembro["name"], ahora)
    observar("Rol PostgreSQL", pg.get("role", "UNKNOWN"), ahora)
    if antes != historial["ultimo"]:
        temporal = archivo.with_suffix(".tmp")
        temporal.write_text(json.dumps(historial))
        os.replace(temporal, archivo)
    bases = [pg, *mongo]
    saludable = all(item["status"] == "UP" for item in nodos + bases)
    snapshot = json.dumps(dict(status="UP" if saludable else "DEGRADED",
                               data=dict(nodes=nodos, databases=bases, sampledAt=ahora,
                                         failoverEvents=historial["eventos"]))).encode()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/health" or snapshot is None:
            self.send_error(503)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(snapshot)


if __name__ == "__main__":
    servidor = ThreadingHTTPServer(("", 8090), Handler)
    Thread(target=servidor.serve_forever, daemon=True).start()
    while True:
        muestreo()
        time.sleep(2)
