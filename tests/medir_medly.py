"""Mide una copia aislada de Medly con Python 3 y Docker Compose."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from http.client import HTTPException
import json
import math
from pathlib import Path
import re
import subprocess
from threading import Event
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4


SCENARIOS = (
    "base", "gateway", "dominio", "auditoria", "postgresql", "mongodb",
    "red", "escrituras", "usuarios",
)
APPLICATIONS = {"gateway": "gateway-a1", "dominio": "modulo-b", "auditoria": "modulo-c"}
ENGINES = {"postgresql": "PostgreSQL", "mongodb": "MongoDB"}
POST_PAYLOAD = {
    "medico_id": "MED-PRUEBA",
    "fecha_hora": (datetime.now(timezone.utc) + timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "motivo": "Carga sintética para la presentación de Medly",
}


def command(*args, timeout=45):
    result = subprocess.run(args, capture_output=True, encoding="utf-8", timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"{' '.join(args[:4])}: {result.stderr.strip()}")
    return result.stdout.strip()


def request(url, path, key=None):
    start = monotonic()
    headers = {}
    payload = None
    if key is not None:
        headers = {"Content-Type": "application/json", "Idempotency-Key": key}
        payload = json.dumps({**POST_PAYLOAD, "paciente_id": key}).encode()
    code, data, response_headers = 0, {}, {}
    try:
        with urlopen(Request(url + path, data=payload, headers=headers), timeout=7) as response:
            code, response_headers = response.status, dict(response.headers.items())
            body = response.read()
        if key is not None or path.endswith("/health"):
            data = json.loads(body)
    except HTTPError as error:
        code = error.code
        error.close()
    except (OSError, HTTPException, ValueError):
        pass
    return start, monotonic(), code, data, {name.lower(): value for name, value in response_headers.items()}


def percentile(values, quantile):
    ordered = sorted(values)
    return round(ordered[math.ceil(quantile * len(ordered)) - 1], 2) if ordered else None


def measure(rows, duration):
    writes = [row for row in rows if row["method"] == "POST"]
    latencies = [row["ms"] for row in rows]
    status = Counter(row["code"] for row in rows)
    return {
        "seconds": round(duration, 2),
        "requests": len(rows),
        "requests_per_second": round(len(rows) / duration, 2),
        "tps": round(sum(row["code"] == 201 for row in writes) / duration, 2),
        "p95_ms": percentile(latencies, .95),
        "p99_ms": percentile(latencies, .99),
        "http_5xx_percent": round(100 * sum(n for code, n in status.items() if 500 <= code < 600) / len(rows), 2),
        "status_codes": dict(status),
        "gateway_nodes": dict(Counter(row["gateway"] for row in rows if row["gateway"])),
        "domain_nodes": dict(Counter(row["domain"] for row in rows if row["domain"])),
        "audit_nodes": dict(Counter(row["audit_node"] for row in rows if row["audit_node"])),
    }


def memory_mib(reading):
    displayed = reading.split("/")[0].strip()
    match = re.fullmatch(r"([\d.]+)\s*(B|KiB|MiB|GiB|TiB)", displayed)
    if match is None:
        return None
    units = {"B": 1 / 1024**2, "KiB": 1 / 1024, "MiB": 1, "GiB": 1024, "TiB": 1024**2}
    return float(match[1]) * units[match[2]]


def resource_peaks(samples):
    cpu, memory = {}, {}
    for sample in samples:
        for entry in sample["containers"]:
            name = entry["Name"]
            if entry["CPUPerc"].endswith("%"):
                cpu[name] = max(cpu.get(name, 0), float(entry["CPUPerc"].rstrip("%")))
            used = memory_mib(entry["MemUsage"])
            if used is not None:
                memory[name] = max(memory.get(name, 0), round(used, 2))
    return {"snapshots": len(samples), "cpu_percent": cpu, "memory_mib": memory}


def recovery(probes, injected, applied):
    streak = []
    for row in probes:
        if row["started"] < applied:
            continue
        if row["code"] == 201 and row["audit"] == "confirmed":
            streak.append(row)
            if len(streak) == 5:
                return round(streak[0]["ended"] - injected, 2)
        else:
            streak.clear()
    return None


def compose_args(project):
    if not re.fullmatch(r"medly-mediciones-[a-z0-9-]+", project):
        raise ValueError("Usa un proyecto aislado medly-mediciones-* con datos sintéticos.")
    return ["docker", "compose", "-p", project, "-f", "docker-compose.yml"]


def prepare(project, override, url):
    match = re.fullmatch(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})", url)
    if not match or int(match[1]) > 65535:
        raise ValueError("Usa una URL HTTP local con puerto explícito.")
    compose = compose_args(project)
    config = json.loads(command(*compose, "config", "--format", "json"))
    content = ["services:"]
    for service, settings in config["services"].items():
        if "container_name" in settings or service in ("haproxy", "frontend"):
            content.extend([f"  {service}:", f"    container_name: {project}-{service}"])
        if service in ("haproxy", "frontend"):
            port = match[1] if service == "haproxy" else "13000"
            content.extend(["    ports: !override", f'      - "127.0.0.1:{port}:8080"'])
    override_text = "\n".join(content) + "\n"
    if override.exists() and override.read_text(encoding="utf-8") != override_text:
        raise ValueError(f"El archivo {override} ya contiene otra configuración.")
    override.write_text(override_text, encoding="utf-8")
    command(*compose, "-f", str(override), "up", "--build", "-d", "--wait", "--wait-timeout", "200", timeout=360)


class Campaign:
    def __init__(self, project, override, url, output):
        self.project = project
        self.compose = [*compose_args(project), "-f", str(override)]
        self.url = url
        address = command(*self.compose, "port", "haproxy", "8080")
        if address != url.removeprefix("http://") or not address.startswith("127.0.0.1:"):
            raise ValueError("La URL debe corresponder al HAProxy local del proyecto de pruebas.")
        self.output = output
        output.mkdir(parents=True, exist_ok=True)
        self.container_ids = command(*self.compose, "ps", "--status", "running", "-q").splitlines()
        self.run_id = uuid4().hex[:10]

    def dashboard(self):
        return request(self.url, "/api/dashboard/health")[3]

    def wait_ready(self):
        deadline = monotonic() + 100
        while monotonic() < deadline:
            snapshot = self.dashboard()
            databases = snapshot.get("data", {}).get("databases", [])
            if snapshot.get("status") == "UP" and any(
                node.get("synchronous") and node.get("role") == "SECONDARY"
                for node in databases if node["engine"] == "PostgreSQL"
            ):
                return snapshot["data"]
            sleep(1)
        raise RuntimeError("El panel no reportó todos los nodos UP y PostgreSQL síncrono.")

    def exercise(self, scenario, snapshot):
        print(f"Inicio: {scenario}", flush=True)
        phases = [(8, 75 if scenario == "postgresql" else 42, .2)]
        if scenario == "escrituras":
            phases = [(48, 35, 0)]
        elif scenario == "usuarios":
            phases = [(users, 15, .15) for users in (10, 30, 60, 100)]
        target = APPLICATIONS.get(scenario)
        if scenario == "red":
            target = "modulo-b"
        if scenario in ENGINES:
            target = next(
                node["composeService"] for node in snapshot["databases"]
                if node["engine"] == ENGINES[scenario] and node["role"] == "PRIMARY"
            )

        probes, samples, observations = [], [], []
        cancel = Event()
        injection = {}
        operation_prefix = f"m{self.run_id}-{scenario}"

        def send(key, path, phase):
            started, ended, code, data, headers = request(self.url, path, key)
            return {
                "started": started, "ended": ended, "ms": round((ended - started) * 1000, 3),
                "code": code, "method": "POST" if key is not None else "GET", "phase": phase,
                "id": data.get("data", {}).get("cita_id") if key else None,
                "audit": headers.get("x-audit-status"), "gateway": headers.get("x-node-id"),
                "domain": headers.get("x-domain-node"), "audit_node": headers.get("x-audit-node"),
            }

        def worker(worker_number, phase, deadline, spacing):
            rows = []
            while monotonic() < deadline:
                count = len(rows)
                read = scenario == "usuarios" and (worker_number + count) % 5 < 4
                key = f"{operation_prefix}-{phase}-{worker_number}-{count}"
                if not read:
                    rows.append(send(key, "/api/citas", phase))
                else:
                    path = ("/api/citas" if (worker_number + count) % 2
                            else "/api/auditoria/eventos/cita/cita_98a7b6c5")
                    rows.append(send(None, path, phase))
                if spacing:
                    sleep(max(0, min(deadline, rows[-1]["started"] + spacing) - monotonic()))
            return rows

        def collect_stats():
            while not cancel.is_set():
                reading = command("docker", "stats", "--no-stream", "--format", "{{json .}}", *self.container_ids)
                samples.append({"at": monotonic(), "containers": [json.loads(line) for line in reading.splitlines()]})
                cancel.wait(2)

        def collect_health():
            while not cancel.is_set():
                data = self.dashboard().get("data")
                if data:
                    observations.append({"at": monotonic(), "data": data})
                cancel.wait(.4)

        def probe():
            while not cancel.is_set():
                row = send(f"{operation_prefix}-probe-{len(probes)}", "/api/citas", "probe")
                probes.append(row)
                cancel.wait(max(0, 1 - (row["ended"] - row["started"])))

        def inject():
            if cancel.wait(8):
                return
            injection["at"] = monotonic()
            if scenario == "red":
                command("docker", "network", "disconnect", f"{self.project}_postgresql", container_id)
            else:
                command("docker", "stop", "-t", "0", container_id)
            injection["command_finished"] = monotonic()
            print(f"Falla aplicada: {scenario} / {target}", flush=True)

        container_id = command(*self.compose, "ps", "-q", target) if target else None
        phase_results, rows = [], []
        try:
            with ThreadPoolExecutor(max_workers=4) as background:
                stats_job = background.submit(collect_stats)
                jobs = [stats_job]
                if target:
                    jobs.extend(background.submit(fn) for fn in (probe, collect_health, inject))
                try:
                    for phase, (users, duration, spacing) in enumerate(phases):
                        with ThreadPoolExecutor(max_workers=users) as workers:
                            start = monotonic()
                            active = [
                                workers.submit(worker, n, phase, start + duration, spacing)
                                for n in range(users)
                            ]
                            phase_rows = [row for result in active for row in result.result()]
                        elapsed = monotonic() - start
                        rows.extend(phase_rows)
                        phase_results.append({"users": users, **measure(phase_rows, elapsed)})
                finally:
                    cancel.set()
                for job in jobs:
                    job.result()
        finally:
            if "command_finished" in injection:
                if scenario == "red":
                    command("docker", "network", "connect", "--alias", target, f"{self.project}_postgresql", container_id)
                else:
                    command("docker", "start", container_id)

        detection = promotion = rto = None
        if target:
            injected = injection["at"]
            for observation in observations:
                if observation["at"] < injected:
                    continue
                data = observation["data"]
                observed = round(observation["at"] - injected, 2)
                if detection is None and any(
                    node["composeService"] == target and node["status"] == "DOWN"
                    for node in data["nodes"] + data["databases"]
                ):
                    detection = observed
                if scenario in ENGINES and promotion is None and any(
                    node["engine"] == ENGINES[scenario] and node["role"] == "PRIMARY"
                    and node["composeService"] != target and node["status"] == "UP"
                    for node in data["databases"]
                ):
                    promotion = observed
            rto = recovery(probes, injected, injection["command_finished"])

        self.wait_ready()
        integrity = self.verify_integrity(rows + probes, operation_prefix)
        result = {
            **measure(rows, sum(phase["seconds"] for phase in phase_results)),
            "scenario": scenario, "phases": phase_results, "target": target,
            "detection_seconds": detection, "promotion_seconds": promotion, "rto_seconds": rto,
            "resources": resource_peaks(samples), "integrity": integrity,
        }
        evidence = {**result, "requests_raw": rows, "probes": probes,
                    "injection": injection, "observations": observations, "stats_raw": samples}
        (self.output / f"{scenario}.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=True), flush=True)
        return result

    def verify_integrity(self, rows, operation_prefix):
        acknowledged = [row for row in rows if row["method"] == "POST" and row["code"] == 201]
        if any(not row["id"] for row in acknowledged):
            raise RuntimeError("Una respuesta HTTP 201 no incluía el identificador de cita.")
        ids = {row["id"] for row in acknowledged}
        confirmed = {row["id"] for row in acknowledged if row["audit"] == "confirmed"}
        query = f"SELECT cita_id FROM citas WHERE paciente_id LIKE '{operation_prefix}-%'"
        postgres = set(command(*self.compose, "exec", "-T", "-e", "PGPASSWORD=postgres",
                               "db-relacional", "psql", "-h",
                               "pg-router", "-U", "postgres", "-d", "citas_db",
                               "-At", "-c", query).splitlines())
        mongo_url = "mongodb://mongo-1:27017,mongo-2:27017,mongo-3:27017/medly_audit?replicaSet=rs0"
        script = (
            'db.eventos_auditoria.find({tipoOperacion:"CREACION"},{_id:0,citaId:1})'
            '.forEach(e => print(e.citaId))'
        )
        events = Counter(command(*self.compose, "exec", "-T", "mongo-1", "mongosh",
                                 mongo_url, "--quiet", "--eval", script).splitlines())
        return {
            "acknowledged_citas": len(acknowledged), "missing_citas": len(ids - postgres),
            "duplicate_acknowledged_citas": len(acknowledged) - len(ids),
            "acknowledged_events": len(confirmed), "missing_acknowledged_events": len(confirmed - events.keys()),
            "citas_without_event": len(ids - events.keys()),
            "duplicate_events": sum(max(0, events[cita] - 1) for cita in ids),
            "unacknowledged_persisted_citas": len(postgres - ids),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preparar", action="store_true", help="Levanta el Compose aislado antes de medir.")
    parser.add_argument("project")
    parser.add_argument("override", type=Path)
    parser.add_argument("url")
    parser.add_argument("output", type=Path)
    parser.add_argument("scenarios", nargs="*", choices=SCENARIOS, default=None)
    args = parser.parse_args()
    if args.preparar:
        prepare(args.project, args.override, args.url)
    campaign = Campaign(args.project, args.override, args.url, args.output)
    campaign.wait_ready()
    _, _, status, data, headers = request(campaign.url, "/api/citas", f"m{campaign.run_id}-preflight")
    if status != 201 or headers.get("x-audit-status") != "confirmed":
        raise RuntimeError(f"La escritura de control falló: HTTP {status}; {data}")
    for scenario in args.scenarios or SCENARIOS:
        campaign.exercise(scenario, campaign.wait_ready())


if __name__ == "__main__":
    main()
