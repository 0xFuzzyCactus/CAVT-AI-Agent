"""Run the development stack on loopback without a container engine."""

import argparse
import os
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from dotenv import dotenv_values

from scripts.setup_env import ROOT

HOST = "127.0.0.1"


@contextmanager
def postgres(data: Path, password: str) -> Iterator[None]:
    """Use pgserver's binaries with a private Unix socket and no TCP listener."""
    try:
        binaries = Path(distribution("pgserver").locate_file("pgserver/pginstall/bin"))
    except PackageNotFoundError:
        raise SystemExit("Native PostgreSQL unavailable. Use Docker Compose (make up).") from None
    if len(os.fsencode(data / ".s.PGSQL.5432")) >= 104:
        raise SystemExit("Use a shorter checkout path for the database socket or run make up.")
    data.mkdir(parents=True, mode=0o700, exist_ok=True)
    if not (data / "PG_VERSION").exists():
        subprocess.run(
            [
                binaries / "initdb",
                "-D",
                data,
                "--locale=C",
                "--encoding=UTF8",
                "--auth-local=trust",
                "--auth-host=reject",
                "-U",
                "postgres",
            ],
            check=True,
        )
    ctl = [binaries / "pg_ctl", "-D", data, "-w", "-t", "30"]
    subprocess.run(
        [*ctl, "-l", data / "server.log", "-o", "-h '' -k . -p 5432", "start"],
        check=True,
    )
    try:
        subprocess.run(
            [
                binaries / "psql",
                "-X",
                "-h",
                data,
                "-p",
                "5432",
                "-d",
                "postgres",
                "-U",
                "postgres",
                "-f",
                ROOT / "scripts/init-db.sql",
            ],
            env={**os.environ, "CAVT_DB_PASSWORD": password},
            check=True,
        )
        yield
    finally:
        subprocess.run([*ctl, "-m", "fast", "stop"], check=True)


@contextmanager
def service(module: str, *args: str, **environment: str) -> Iterator[subprocess.Popen]:
    process = subprocess.Popen(
        [sys.executable, "-m", module, *args],
        env={**os.environ, **environment},
        cwd=ROOT,
        start_new_session=True,
    )
    try:
        yield process
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def wait_for(process: subprocess.Popen, url: str) -> None:
    deadline = time.monotonic() + 45
    with httpx.Client(timeout=4, trust_env=False) as client:
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise SystemExit(f"{url} exited before becoming ready.")
            try:
                if client.get(url).status_code == 200:
                    return
            except httpx.TransportError:
                pass
            time.sleep(0.3)
    raise SystemExit(f"Timed out waiting for {url}. Check the logs and run make setup.")


def ports(smoke: bool, settings: dict) -> tuple[str, str]:
    with socket.socket() as api, socket.socket() as ui:
        for sock, key, default in [(api, "API_PORT", 8000), (ui, "UI_PORT", 8501)]:
            try:
                port = 0 if smoke else int(settings.get(key) or default)
                sock.bind((HOST, port))
            except (OSError, ValueError, OverflowError) as exc:
                raise SystemExit(f"Check {key} in .env: {exc}") from exc
        return str(api.getsockname()[1]), str(ui.getsockname()[1])


def verify_smoke_endpoints(api_url: str) -> None:
    """Verify liveness, readiness, and fail-closed RBAC boundaries on a booted stack."""
    with httpx.Client(timeout=5, trust_env=False) as client:
        health_res = client.get(f"{api_url}/health")
        if health_res.status_code != 200 or health_res.json().get("status") != "ok":
            raise SystemExit(f"Unexpected /health response: {health_res.status_code}")

        query_res = client.post(
            f"{api_url}/query",
            json={"query": "ما أحدث إجراء مشتريات معتمد؟", "language": "ar"},
        )
        if query_res.status_code != 401:
            raise SystemExit(
                f"Expected 401 for unauthenticated /query, got {query_res.status_code}"
            )

        doc_res = client.get(f"{api_url}/documents/DOC-001")
        if doc_res.status_code != 401:
            raise SystemExit(
                f"Expected 401 for unauthenticated /documents/DOC-001, got {doc_res.status_code}"
            )


def run(smoke: bool) -> None:
    settings = dotenv_values(ROOT / ".env")
    password = settings.get("CAVT_DB_PASSWORD")
    if not password:
        raise SystemExit("Run make setup and check CAVT_DB_PASSWORD in .env.")
    api_port, ui_port = ports(smoke, settings)
    api_url = f"http://{HOST}:{api_port}"
    ui_url = f"http://{HOST}:{ui_port}"
    with ExitStack() as stack:
        data = ROOT / ".local/postgres"
        if smoke:
            data = Path(stack.enter_context(TemporaryDirectory(prefix="cavt-"))) / "db"
        stack.enter_context(postgres(data, password))
        api = stack.enter_context(
            service(
                "uvicorn",
                "src.api.main:app",
                "--host",
                HOST,
                "--port",
                api_port,
                PGHOST=str(data),
                TESSDATA_PREFIX=str(ROOT / ".local/tessdata"),
            )
        )
        wait_for(api, f"{api_url}/ready")
        ui = stack.enter_context(
            service(
                "streamlit",
                "run",
                "src/ui/app.py",
                "--server.headless=true",
                f"--server.address={HOST}",
                f"--server.port={ui_port}",
                CAVT_API_URL=api_url,
                STREAMLIT_BROWSER_GATHER_USAGE_STATS="false",
            )
        )
        wait_for(ui, f"{ui_url}/_stcore/health")
        print(f"UI {ui_url}  |  API {api_url}/docs  |  Dependencies {api_url}/ready", flush=True)
        if smoke:
            verify_smoke_endpoints(api_url)
            print("Smoke check passed. Stopping temporary services.", flush=True)
            return
        print("Press Ctrl+C to stop.", flush=True)
        while api.poll() is None and ui.poll() is None:
            time.sleep(0.5)
        raise SystemExit("A development service exited unexpectedly.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true", help="Use temporary storage and free ports")
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        run(parser.parse_args().smoke)
    except KeyboardInterrupt:
        pass
