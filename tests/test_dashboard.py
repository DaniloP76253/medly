import http.client
import json
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from threading import Thread
from unittest.mock import patch
from urllib.error import HTTPError, URLError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "monitor"))
import control
import monitor


class MonitorTest(unittest.TestCase):
    def test_observa_caidas_recuperaciones_y_cambios_reales_de_primario(self):
        previo = {"node": "dominio-b2", "previous": "DOWN", "current": "UP", "timestamp": "2026-01-01T12:00:00Z"}
        historial = {"ultimo": {}, "eventos": [previo]}
        stats = "svname,status\n" + "\n".join(f"{nodo},UP" for nodo in monitor.NODOS)
        estados = {
            "http://haproxy:8404/stats;csv": stats,
            "http://db-relacional:8008/patroni": '{"state":"running","role":"primary"}',
            "http://db-relacional:8008/primary": "{}",
            "http://db-replica:8008/patroni": '{"state":"running","role":"replica","sync_standby":true}',
            "http://haproxy:6001/api/auditoria/topologia": self.mongo("mongo-1"),
        }

        def leer(url):
            valor = estados[url]
            if isinstance(valor, Exception):
                raise valor
            return valor

        with tempfile.TemporaryDirectory() as directorio, patch.multiple(
            monitor, archivo=Path(directorio) / "eventos.json", historial=historial, leer=leer,
        ):
            monitor.muestreo()
            muestra = json.loads(monitor.snapshot)
            self.assertEqual(muestra["status"], "UP")
            self.assertEqual(len(muestra["data"]["nodes"]), 6)
            self.assertEqual(len(muestra["data"]["databases"]), 5)
            self.assertEqual(muestra["data"]["failoverEvents"], [previo])

            estados["http://haproxy:8404/stats;csv"] = stats.replace("b1,UP", "b1,DOWN")
            estados["http://db-relacional:8008/patroni"] = URLError("detenido")
            estados["http://db-replica:8008/patroni"] = '{"state":"running","role":"primary"}'
            estados["http://db-replica:8008/primary"] = HTTPError("", 503, "Sin liderazgo", None, None)
            estados["http://haproxy:6001/api/auditoria/topologia"] = URLError("elección")
            monitor.muestreo()
            muestra = json.loads(monitor.snapshot)
            self.assertEqual(muestra["status"], "DEGRADED")
            self.assertEqual(len(muestra["data"]["databases"]), 5)
            self.assertFalse(any(e.get("kind") == "failover" for e in muestra["data"]["failoverEvents"]))

            estados["http://db-replica:8008/primary"] = "{}"
            estados["http://haproxy:6001/api/auditoria/topologia"] = self.mongo("mongo-2", "mongo-1")
            monitor.muestreo()
            estados["http://haproxy:8404/stats;csv"] = stats
            estados["http://db-relacional:8008/patroni"] = '{"state":"running","role":"replica","sync_standby":true}'
            monitor.muestreo()
            monitor.muestreo()
            eventos = json.loads(monitor.archivo.read_text())["eventos"]
            self.assertEqual(eventos, json.loads(monitor.snapshot)["data"]["failoverEvents"])
            self.assertEqual(eventos[-1], previo)
            self.assertCountEqual(
                [(e["node"], e["previous"], e["current"]) for e in eventos if e.get("kind") == "failover"],
                [("Primario PostgreSQL", "db-relacional", "db-replica"),
                 ("Primario MongoDB", "mongo-1:27017", "mongo-2:27017")],
            )
            for nombre in ("dominio-b1", "db-relacional"):
                self.assertEqual([e["current"] for e in eventos[:-1] if e["node"] == nombre], ["UP", "DOWN"])

    @staticmethod
    def mongo(primario, detenido=None):
        return json.dumps([
            dict(name=f"{nodo}:27017", status="DOWN" if nodo == detenido else "UP",
                 role="PRIMARY" if nodo == primario else "SECONDARY") for nodo in monitor.MONGO
        ])


class ControlTest(unittest.TestCase):
    def test_origen_local_y_acciones_limitadas_a_compose(self):
        estado = {"modulo-b2": "running"}
        identificador = "a" * 64

        def docker_falso(accion, *argumentos, **opciones):
            if accion == "compose":
                return "\n".join(json.dumps(dict(Service="modulo-b2", Name=nombre, ID=id_contenedor,
                                                  State=estado["modulo-b2"], Health=""))
                                 for nombre, id_contenedor in (("medly-modulo-b2", identificador),
                                                               ("medly-modulo-b2-run-123", "b" * 64)))
            estado["modulo-b2"] = "exited" if accion == "stop" else "running"
            return ""

        with tempfile.TemporaryDirectory() as directorio, patch.object(
            control, "docker", side_effect=docker_falso,
        ) as docker, control.ThreadingUnixStreamServer(
            str(Path(directorio) / "control.sock"), control.Handler,
        ) as servidor:
            hilo = Thread(target=servidor.serve_forever, daemon=True)
            hilo.start()
            self.addCleanup(hilo.join, 3)
            try:
                cabeceras = {"Origin": "http://localhost:3000", "X-Medly-Local": "1"}
                cliente = http.client.HTTPConnection("localhost", 3000, timeout=2)
                self.addCleanup(cliente.close)

                def conectar():
                    cliente.sock = socket.socket(socket.AF_UNIX)
                    cliente.sock.settimeout(cliente.timeout)
                    cliente.sock.connect(servidor.server_address)

                cliente.connect = conectar

                def pedir(metodo, ruta, headers):
                    cliente.request(metodo, ruta, headers=headers)
                    respuesta = cliente.getresponse()
                    cuerpo = respuesta.read()
                    return respuesta.status, json.loads(cuerpo) if cuerpo else {}

                self.assertEqual(pedir("POST", "/nodos/modulo-b2/stop", {})[0], 403)
                self.assertEqual(pedir("POST", "/nodos/modulo-b2/stop", cabeceras | {"Host": "otro:3000"})[0], 403)
                self.assertEqual(pedir("POST", "/nodos/modulo-b2/stop", cabeceras | {"Origin": "http://otro:3000"})[0], 403)
                self.assertEqual(pedir("POST", "/nodos/modulo-b2/stop", {"Origin": cabeceras["Origin"]})[0], 403)
                self.assertEqual(pedir("POST", "/nodos/haproxy/stop", cabeceras)[0], 404)
                self.assertEqual(pedir("POST", "/nodos/modulo-b2/rm", cabeceras)[0], 404)
                docker.assert_not_called()
                self.assertEqual(pedir("POST", "/nodos/modulo-b2/stop", cabeceras)[0], 200)
                docker.assert_called_with("stop", identificador, timeout=30)
                codigo, datos = pedir("GET", "/nodos", {})
                self.assertEqual(codigo, 200)
                self.assertEqual(next(n["state"] for n in datos["nodos"] if n["service"] == "modulo-b2"), "exited")
                self.assertEqual(pedir("POST", "/nodos/modulo-b2/start", cabeceras)[0], 200)
                docker.assert_called_with("start", identificador, timeout=30)
            finally:
                servidor.shutdown()
