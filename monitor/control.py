"""Control optativo del Compose de demostración desde el navegador local."""
import json
import os
import re
import socket
import subprocess
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from socketserver import ThreadingUnixStreamServer
from threading import Lock

from monitor import MONGO, NODOS, POSTGRES


RAIZ = Path(__file__).resolve().parent.parent
HOSTS_LOCALES = {"localhost:3000", "127.0.0.1:3000"}
SERVICIOS = {compose: nombre for _, nombre, _, compose in NODOS.values()}
SERVICIOS.update({nodo: f"PostgreSQL · {nodo}" for nodo in POSTGRES})
SERVICIOS.update({nodo: f"MongoDB · {nodo}" for nodo in MONGO})
OPERACION = Lock()


def docker(*argumentos, timeout=8):
    return subprocess.run(
        ["docker", *argumentos],
        cwd=RAIZ, capture_output=True, text=True, timeout=timeout, check=True,
    ).stdout


def contenedores(*servicios):
    salida = docker("compose", "-f", str(RAIZ / "docker-compose.yml"), "ps",
                    "--all", "--orphans=false", "--no-trunc", "--format", "json", *servicios).strip()
    filas = json.loads(salida) if salida.startswith("[") else [json.loads(fila) for fila in salida.splitlines()]
    # Los nombres fijos de Compose excluyen contenedores temporales de `compose run`.
    return {fila["Service"]: fila for fila in filas if fila["Name"] == f"medly-{fila['Service']}"}


def consultar():
    estados = contenedores(*SERVICIOS)
    return [
        dict(service=servicio, name=nombre, state=estados.get(servicio, {}).get("State", "absent"),
             health=estados.get(servicio, {}).get("Health", ""))
        for servicio, nombre in SERVICIOS.items()
    ]


class Handler(BaseHTTPRequestHandler):
    def address_string(self):
        return "local"

    def responder(self, codigo, datos):
        cuerpo = json.dumps(datos).encode()
        self.send_response(codigo)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def origen_local(self):
        host = self.headers.get("Host")
        origen = self.headers.get("Origin")
        if host in HOSTS_LOCALES and (origen == f"http://{host}" or (self.command == "GET" and origen is None)):
            return True
        self.responder(403, {"mensaje": "Abre el panel local de Medly para acceder al controlador."})
        return False

    def do_GET(self):
        if not self.origen_local():
            return
        if self.path != "/nodos":
            self.responder(404, {"mensaje": "Ruta desconocida."})
            return
        try:
            nodos = consultar()
        except (OSError, subprocess.SubprocessError, ValueError, KeyError):
            self.responder(503, {"mensaje": "Docker Compose no responde. Comprueba que Docker esté iniciado."})
            return
        self.responder(200, {"nodos": nodos})

    def do_POST(self):
        if not self.origen_local():
            return
        if self.headers.get("X-Medly-Local") != "1":
            self.responder(403, {"mensaje": "Envía la acción desde el panel de Medly."})
            return
        partes = self.path.split("/")
        if (len(partes) != 4 or partes[1] != "nodos"
                or partes[2] not in SERVICIOS or partes[3] not in ("stop", "start")):
            self.responder(404, {"mensaje": "Servicio o acción fuera del laboratorio."})
            return
        if not OPERACION.acquire(blocking=False):
            self.responder(409, {"mensaje": "Hay una acción en curso."})
            return
        _, _, servicio, accion = partes
        try:
            identificador = contenedores(servicio).get(servicio, {}).get("ID", "")
            if not re.fullmatch("[0-9a-f]{64}", identificador):
                codigo, mensaje = 409, "No se encontró el contenedor del servicio en este proyecto."
            else:
                # La acción por ID afecta a ese nodo incluso si sus dependencias siguen detenidas.
                docker(accion, identificador, timeout=30)
                resultado = "detenido" if accion == "stop" else "iniciado"
                codigo, mensaje = 200, f"{SERVICIOS[servicio]} {resultado}."
        except (OSError, subprocess.SubprocessError, ValueError, KeyError):
            codigo, mensaje = 503, "Docker no confirmó la acción. Actualiza el estado del servicio."
        finally:
            OPERACION.release()
        self.responder(codigo, {"mensaje": mensaje})


if __name__ == "__main__":
    os.chdir(RAIZ / "monitor")
    ruta = Path("control.sock")
    if ruta.is_socket():
        with socket.socket(socket.AF_UNIX) as cliente:
            try:
                cliente.connect(str(ruta))
            except ConnectionRefusedError:
                ruta.unlink()
            else:
                raise SystemExit("El controlador local de Medly ya está en ejecución.")
    os.umask(0o177)
    with ThreadingUnixStreamServer(str(ruta), Handler) as servidor:
        try:
            print("Controles disponibles en http://localhost:3000/#resiliencia", flush=True)
            servidor.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            ruta.unlink(missing_ok=True)
