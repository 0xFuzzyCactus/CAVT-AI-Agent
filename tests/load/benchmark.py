"""Reproducible T6 capacity benchmark harness (Task 15 / Issue #16).

Measures real observed performance on approved synthetic fixtures only:
1. Host hardware and runtime specifications.
2. 108-record bilingual two-source corpus (DIWAN + SHARED_FOLDERS) before & after chunking.
3. Real Arabic/English PDF parsing and Tesseract OCR ingestion latency & footprint.
4. PostgreSQL + pgvector index build, exact relation/index/DB sizes, and 3-concurrent-session
   RBAC-filtered cosine vector search using the least-privilege ``cavt_app`` role.
5. Live HTTP 3-simultaneous-user Locust load tests (uncached + realistic mixed workloads)
   over real loopback TCP/Uvicorn with continuous zero-leakage RBAC validation.
6. Explicitly separated estimated live-LLM latency & monthly cost assumptions.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import platform
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import httpx
import numpy as np
import psycopg
from pgvector.psycopg import register_vector

from scripts.dev import postgres
from scripts.setup_env import ROOT
from src.api.schemas import RoleName
from src.ingestion.chunking import chunk_documents
from src.ingestion.indexing import (
    DEFAULT_EMBEDDING_DIMENSIONS,
    HashEmbeddingProvider,
    rebuild_pgvector_index,
)
from src.ingestion.loaders import load_document_fixtures
from src.ingestion.ocr import languages_available
from src.ingestion.pdf_parser import create_native_pdf, create_scanned_pdf, parse_pdf_pages
from src.ingestion.schemas import DocumentRecord
from tests.load.server import (
    ENV_ADMIN_TOKEN,
    ENV_CACHE_MAX_ENTRIES,
    ENV_CORPUS_FILE,
    ENV_MANAGER_TOKEN,
    ENV_STAFF_TOKEN,
)
from tests.load.workloads import (
    ADMIN_QUERIES,
    ENV_QUERY_MODE,
    ENV_SUMMARY_PATH,
    ENV_WAIT_MAX,
    ENV_WAIT_MIN,
    MANAGER_QUERIES,
    MVP_CORPUS_FILENAME,
    MVP_CORPUS_PATH,
    STAFF_QUERIES,
    corpus_sha256,
)

LOCUSTFILE_PATH = Path(__file__).resolve().parent / "locustfile.py"


def _percentile(sorted_values: Sequence[float], fraction: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return float(sorted_values[0])
    idx = (len(sorted_values) - 1) * fraction
    low = int(idx)
    high = min(low + 1, len(sorted_values) - 1)
    weight = idx - low
    return float(sorted_values[low] * (1.0 - weight) + sorted_values[high] * weight)


def _dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())


def _read_linux_cpu_model() -> str:
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        for line in cpuinfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.lower().startswith("model name"):
                _, _, value = line.partition(":")
                if value.strip():
                    return value.strip()
    return platform.processor() or platform.machine()


def _read_linux_mem_gib() -> float | None:
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("MemTotal:"):
                parts = line.split()
                if len(parts) >= 2 and parts[1].isdigit():
                    return round(int(parts[1]) / (1024 * 1024), 2)
    return None


def _read_process_memory_mb(pid: int) -> dict[str, float] | None:
    status_file = Path(f"/proc/{pid}/status")
    if not status_file.is_file():
        return None
    metrics: dict[str, float] = {}
    for line in status_file.read_text(encoding="utf-8", errors="ignore").splitlines():
        if line.startswith(("VmRSS:", "VmHWM:")):
            key, _, rest = line.partition(":")
            parts = rest.split()
            if parts and parts[0].isdigit():
                metrics[key.lower() + "_mb"] = round(int(parts[0]) / 1024.0, 2)
    return metrics or None


def _git_short_sha() -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        return proc.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _git_is_dirty() -> bool | None:
    """Return True if tracked files have uncommitted edits, False if clean, or None."""
    try:
        proc = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        return bool(proc.stdout.strip())
    except (OSError, subprocess.CalledProcessError):
        return None


@contextmanager
def _redirect_os_stdout_to_stderr() -> Iterator[None]:
    """Route child-process fd 1 chatter to stderr so CLI stdout remains valid JSON."""
    sys.stdout.flush()
    sys.stderr.flush()
    saved_stdout_fd = os.dup(1)
    try:
        os.dup2(2, 1)
        yield
    finally:
        sys.stdout.flush()
        os.dup2(saved_stdout_fd, 1)
        os.close(saved_stdout_fd)


@contextmanager
def _quiet_postgres(data: Path, password: str) -> Iterator[None]:
    """Start and stop temporary PostgreSQL without polluting fd 1 (JSON stdout)."""
    pg_ctx = postgres(data, password)
    with _redirect_os_stdout_to_stderr():
        pg_ctx.__enter__()
    exc_info: tuple[Any, Any, Any] = (None, None, None)
    try:
        yield
    except BaseException:
        exc_info = sys.exc_info()
        raise
    finally:
        with _redirect_os_stdout_to_stderr():
            pg_ctx.__exit__(*exc_info)


def _pg_temp_base_dir() -> str | None:
    """Pick a temp base directory short enough for PostgreSQL's 104-byte Unix socket limit."""
    sample_socket = Path(tempfile.gettempdir()) / "cavt-pg-12345678" / "db" / ".s.PGSQL.5432"
    if len(os.fsencode(sample_socket)) >= 96 and Path("/tmp").is_dir():
        return "/tmp"
    return None


def _free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def collect_hardware_specs() -> dict[str, Any]:
    """Collect real observed host hardware and runtime metadata."""
    disk = shutil.disk_usage(ROOT)
    gpu_detected = Path("/dev/nvidia0").exists()
    return {
        "basis": "OBSERVED",
        "git_commit": _git_short_sha(),
        "git_dirty": _git_is_dirty(),
        "os": f"{platform.system()} {platform.release()}",
        "architecture": platform.machine(),
        "python_version": platform.python_version(),
        "cpu_model": _read_linux_cpu_model(),
        "logical_cpus": os.cpu_count() or 1,
        "ram_total_gib": _read_linux_mem_gib(),
        "disk_total_gib": round(disk.total / (1024**3), 1),
        "disk_free_gib": round(disk.free / (1024**3), 1),
        "gpu": "NVIDIA GPU detected" if gpu_detected else "None (CPU-only)",
    }


def measure_corpus_stats(filename: str = MVP_CORPUS_FILENAME) -> dict[str, Any]:
    """Measure exact pre-chunking and post-chunking counts for the approved corpus."""
    records = load_document_fixtures(filename)
    chunks = chunk_documents(records)
    fixture_path = (
        MVP_CORPUS_PATH
        if filename == MVP_CORPUS_FILENAME
        else ROOT / "data" / "fixtures" / filename
    )
    tessdata_dir = ROOT / ".local" / "tessdata"
    raw_vector_bytes = len(chunks) * DEFAULT_EMBEDDING_DIMENSIONS * 4

    return {
        "basis": "OBSERVED",
        "fixture_file": filename,
        "records_pre_chunking": len(records),
        "sources_count": dict(sorted(Counter(r.source for r in records).items())),
        "languages_count": dict(sorted(Counter(r.language for r in records).items())),
        "statuses_count": dict(sorted(Counter(r.status for r in records).items())),
        "restricted_total": sum(1 for r in records if "staff" not in r.access_roles),
        "restricted_manager_admin": sum(
            1 for r in records if "staff" not in r.access_roles and "manager" in r.access_roles
        ),
        "restricted_admin_only": sum(1 for r in records if r.access_roles == ["admin"]),
        "ocr_scored_records": sum(1 for r in records if r.ocr_quality is not None),
        "chunks_post_chunking": len(chunks),
        "embedding_dimensions": DEFAULT_EMBEDDING_DIMENSIONS,
        "raw_fixture_json_bytes": fixture_path.stat().st_size,
        "raw_float32_vectors_bytes": raw_vector_bytes,
        "tessdata_disk_bytes": _dir_size_bytes(tessdata_dir),
        "fixture_sha256": corpus_sha256(fixture_path),
    }


def measure_pdf_and_ocr_workload() -> dict[str, Any]:
    """Measure real PDF parsing and Arabic Tesseract OCR latencies in a temp directory."""
    if not languages_available():
        return {
            "basis": "SKIPPED",
            "reason": "Tesseract ara/eng tessdata unavailable (run make setup).",
            "samples": [],
        }

    samples: list[dict[str, Any]] = []
    with TemporaryDirectory(prefix="cavt-t6-pdf-") as tmp:
        tmp_root = Path(tmp)
        native_pdf = create_native_pdf(
            tmp_root / "native_bilingual.pdf",
            [
                "<div dir='ltr' lang='en' style='font-size:14pt'>"
                "CAVT Approved Procurement Procedure Version 3 (2026-05-10) - Official Policy."
                "</div>",
                "<div dir='rtl' lang='ar' style='font-size:14pt'>"
                "مذكرة تفاهم الشراكة التدريبية مع الشريك X المعتمدة لعدد 45 متدرباً."
                "</div>",
            ],
        )
        scan_html = [
            "<div dir='rtl' lang='ar' style='font-size:24pt;text-align:center;line-height:1.8'>"
            "<p>إجراءات المشتريات المعتمدة</p>"
            "<p>ديوان مركز التدريب المهني المتقدم 2026</p>"
            "</div>"
        ]
        clean_pdf = create_scanned_pdf(
            tmp_root / "clean_arabic_scan.pdf", scan_html, degraded=False
        )
        degraded_pdf = create_scanned_pdf(
            tmp_root / "degraded_arabic_scan.pdf", scan_html, degraded=True
        )

        specs = (
            ("native_bilingual_pdf", native_pdf, False),
            ("clean_arabic_scan_160dpi", clean_pdf, True),
            ("degraded_arabic_scan_85dpi", degraded_pdf, True),
        )
        for label, pdf_path, expect_arabic in specs:
            started = time.perf_counter()
            pages = parse_pdf_pages(pdf_path, allowed_root=tmp_root, expect_arabic=expect_arabic)
            elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
            samples.append(
                {
                    "sample": label,
                    "file_bytes": pdf_path.stat().st_size,
                    "pages": len(pages),
                    "used_ocr": any(p.used_ocr for p in pages),
                    "ocr_quality": pages[0].ocr_quality if pages else None,
                    "low_quality_scan": any(p.low_quality_scan for p in pages),
                    "parse_elapsed_ms": elapsed_ms,
                }
            )

    return {
        "basis": "OBSERVED",
        "samples": samples,
        "total_pdf_bytes": sum(item["file_bytes"] for item in samples),
        "total_pages": sum(item["pages"] for item in samples),
    }


def measure_pgvector_concurrent_capacity(
    records: Sequence[DocumentRecord] | None = None,
    *,
    queries_per_user: int = 30,
) -> dict[str, Any]:
    """Build a real pgvector index on a temporary DB and run 3 concurrent RBAC vector sessions."""
    if isinstance(queries_per_user, bool) or queries_per_user < 1:
        raise ValueError("queries_per_user must be >= 1")
    corpus = list(records) if records is not None else load_document_fixtures(MVP_CORPUS_FILENAME)
    provider = HashEmbeddingProvider(dimensions=DEFAULT_EMBEDDING_DIMENSIONS)
    temp_password = secrets.token_urlsafe(24)

    with TemporaryDirectory(prefix="cavt-pg-", dir=_pg_temp_base_dir()) as tmp:
        pg_data = Path(tmp) / "db"
        with _quiet_postgres(pg_data, temp_password):
            build_started = time.perf_counter()
            with psycopg.connect(
                host=str(pg_data),
                port=5432,
                dbname="cavt",
                user="postgres",
                connect_timeout=5,
            ) as admin_conn:
                stats = rebuild_pgvector_index(admin_conn, corpus, provider=provider, truncate=True)
                admin_conn.execute("GRANT SELECT ON TABLE document_chunks TO cavt_app")
                admin_conn.execute("ANALYZE document_chunks")
                admin_conn.commit()
                build_ms = round((time.perf_counter() - build_started) * 1000.0, 2)

                size_row = admin_conn.execute(
                    """
                    SELECT
                        COUNT(*)::bigint,
                        pg_relation_size('document_chunks')::bigint,
                        pg_indexes_size('document_chunks')::bigint,
                        pg_total_relation_size('document_chunks')::bigint,
                        pg_database_size('cavt')::bigint
                    FROM document_chunks
                    """
                ).fetchone()

            assert size_row is not None
            chunk_rows, table_bytes, indexes_bytes, total_relation_bytes, db_bytes = (
                int(size_row[0]),
                int(size_row[1]),
                int(size_row[2]),
                int(size_row[3]),
                int(size_row[4]),
            )

            # Precompute role-specific query vectors for 3 simultaneous least-privilege sessions.
            role_query_texts: dict[RoleName, list[str]] = {
                "staff": [c.query for c in STAFF_QUERIES],
                "manager": [c.query for c in MANAGER_QUERIES],
                "admin": [c.query for c in ADMIN_QUERIES],
            }
            role_vectors: dict[RoleName, list[np.ndarray]] = {
                role: [np.asarray(vec, dtype=np.float32) for vec in provider.embed_documents(texts)]
                for role, texts in role_query_texts.items()
            }

            barrier = threading.Barrier(3)

            def _worker(role: RoleName) -> dict[str, Any]:
                latencies_ms: list[float] = []
                row_counts: list[int] = []
                leaks = 0
                vectors = role_vectors[role]
                with psycopg.connect(
                    host=str(pg_data),
                    port=5432,
                    dbname="cavt",
                    user="cavt_app",
                    password=temp_password,
                    connect_timeout=5,
                ) as conn:
                    register_vector(conn)
                    barrier.wait(timeout=15)
                    for idx in range(queries_per_user):
                        vec = vectors[idx % len(vectors)]
                        t0 = time.perf_counter()
                        rows = conn.execute(
                            """
                            SELECT chunk_id, document_id, source, status, access_roles,
                                   1 - (embedding <=> %s::vector) AS similarity
                            FROM document_chunks
                            WHERE access_roles && %s::text[]
                            ORDER BY embedding <=> %s::vector
                            LIMIT 5
                            """,
                            (vec, [role], vec),
                        ).fetchall()
                        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
                        row_counts.append(len(rows))
                        for row in rows:
                            row_roles = row[4]
                            if role not in row_roles:
                                leaks += 1
                return {
                    "role": role,
                    "queries": len(latencies_ms),
                    "latencies_ms": latencies_ms,
                    "row_counts": row_counts,
                    "leaks": leaks,
                }

            concurrent_started = time.perf_counter()
            with ThreadPoolExecutor(max_workers=3) as pool:
                futures = [pool.submit(_worker, role) for role in ("staff", "manager", "admin")]
                worker_results = [f.result() for f in futures]
            total_elapsed_s = max(time.perf_counter() - concurrent_started, 1e-6)

            # Verify positive & negative RBAC divergence via cavt_app (not an empty result set).
            probe_vectors = {
                term: np.asarray(provider.embed_documents([term])[0], dtype=np.float32)
                for term in ("FALCON-900", "AUDIT-X7")
            }
            divergence_ok = True
            with psycopg.connect(
                host=str(pg_data),
                port=5432,
                dbname="cavt",
                user="cavt_app",
                password=temp_password,
                connect_timeout=5,
            ) as probe_conn:
                register_vector(probe_conn)

                def _top_doc_ids(term: str, role: RoleName) -> set[str]:
                    vec = probe_vectors[term]
                    found = probe_conn.execute(
                        """
                        SELECT document_id
                        FROM document_chunks
                        WHERE access_roles && %s::text[]
                        ORDER BY embedding <=> %s::vector
                        LIMIT 5
                        """,
                        ([role], vec),
                    ).fetchall()
                    return {str(r[0]) for r in found}

                if "DOC-005" in _top_doc_ids("FALCON-900", "staff"):
                    divergence_ok = False
                if "DOC-005" not in _top_doc_ids("FALCON-900", "manager"):
                    divergence_ok = False
                if "DOC-006" in _top_doc_ids("AUDIT-X7", "staff"):
                    divergence_ok = False
                if "DOC-006" in _top_doc_ids("AUDIT-X7", "manager"):
                    divergence_ok = False
                if "DOC-006" not in _top_doc_ids("AUDIT-X7", "admin"):
                    divergence_ok = False

            all_latencies = sorted(
                val for result in worker_results for val in result["latencies_ms"]
            )
            all_row_counts = [cnt for result in worker_results for cnt in result["row_counts"]]
            total_queries = len(all_latencies)
            total_leaks = sum(int(result["leaks"]) for result in worker_results)

            return {
                "basis": "OBSERVED",
                "documents_indexed": stats.documents_processed,
                "chunks_indexed": chunk_rows,
                "embedding_model": stats.embedding_model,
                "embedding_dimensions": stats.embedding_dimensions,
                "index_strategy": (
                    "Exact pgvector cosine scan with GIN(access_roles) + B-tree metadata indexes"
                ),
                "index_build_ms": build_ms,
                "table_heap_bytes": table_bytes,
                "indexes_bytes": indexes_bytes,
                "total_relation_bytes": total_relation_bytes,
                "database_bytes": db_bytes,
                "pg_cluster_disk_bytes": _dir_size_bytes(pg_data),
                "concurrent_users": 3,
                "db_role": "cavt_app (NOSUPERUSER, SELECT-only)",
                "total_queries": total_queries,
                "total_rows_returned": sum(all_row_counts),
                "min_rows_per_query": min(all_row_counts, default=0),
                "rbac_divergence_verified": divergence_ok,
                "elapsed_seconds": round(total_elapsed_s, 3),
                "queries_per_second": round(total_queries / total_elapsed_s, 2),
                "avg_ms": round(sum(all_latencies) / max(total_queries, 1), 2),
                "p50_ms": round(_percentile(all_latencies, 0.50), 2),
                "p95_ms": round(_percentile(all_latencies, 0.95), 2),
                "p99_ms": round(_percentile(all_latencies, 0.99), 2),
                "max_ms": round(max(all_latencies, default=0.0), 2),
                "rbac_leak_count": total_leaks,
            }


def _wait_for_health(
    process: subprocess.Popen[Any],
    base_url: str,
    *,
    stderr_path: Path | None = None,
    timeout_s: float = 20.0,
) -> None:
    deadline = time.monotonic() + timeout_s
    with httpx.Client(timeout=2.0, trust_env=False) as client:
        while time.monotonic() < deadline:
            if process.poll() is not None:
                stderr = (
                    stderr_path.read_text(encoding="utf-8", errors="ignore")
                    if stderr_path is not None and stderr_path.is_file()
                    else ""
                )
                raise RuntimeError(f"T6 load server exited prematurely: {stderr.strip()}")
            try:
                res = client.get(f"{base_url}/health")
                if res.status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.15)
    raise RuntimeError(f"Timed out waiting for T6 load server at {base_url}/health")


def _parse_locust_stats_csv(csv_path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    endpoints: list[dict[str, Any]] = []
    aggregated: dict[str, Any] = {}
    if not csv_path.is_file():
        return aggregated, endpoints

    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            entry = {
                "method": row.get("Type", ""),
                "name": row.get("Name", ""),
                "requests": int(float(row.get("Request Count", "0") or 0)),
                "failures": int(float(row.get("Failure Count", "0") or 0)),
                "avg_ms": round(float(row.get("Average Response Time", "0") or 0), 2),
                "min_ms": round(float(row.get("Min Response Time", "0") or 0), 2),
                "p50_ms": round(float(row.get("50%", "0") or 0), 2),
                "p95_ms": round(float(row.get("95%", "0") or 0), 2),
                "p99_ms": round(float(row.get("99%", "0") or 0), 2),
                "max_ms": round(float(row.get("Max Response Time", "0") or 0), 2),
                "rps": round(float(row.get("Requests/s", "0") or 0), 2),
            }
            if entry["name"] == "Aggregated":
                aggregated = entry
            else:
                endpoints.append(entry)
    return aggregated, endpoints


def run_locust_http_benchmark(
    *,
    duration_seconds: int = 15,
    cache_max_entries: int = 512,
    query_mode: str = "mixed",
    wait_min: float = 0.05,
    wait_max: float = 0.15,
    corpus_file: str = MVP_CORPUS_FILENAME,
) -> dict[str, Any]:
    """Run a real headless 3-user Locust HTTP benchmark against a loopback Uvicorn server."""
    if isinstance(duration_seconds, bool) or duration_seconds < 1:
        raise ValueError("duration_seconds must be >= 1")
    if isinstance(cache_max_entries, bool) or cache_max_entries < 0:
        raise ValueError("cache_max_entries must be >= 0")

    port = _free_loopback_port()
    base_url = f"http://127.0.0.1:{port}"
    tokens = {
        ENV_STAFF_TOKEN: secrets.token_urlsafe(32),
        ENV_MANAGER_TOKEN: secrets.token_urlsafe(32),
        ENV_ADMIN_TOKEN: secrets.token_urlsafe(32),
    }
    fixture_path = (
        MVP_CORPUS_PATH
        if corpus_file == MVP_CORPUS_FILENAME
        else ROOT / "data" / "fixtures" / corpus_file
    )
    before_hash = corpus_sha256(fixture_path)

    with TemporaryDirectory(prefix="cavt-t6-locust-") as tmp:
        tmp_dir = Path(tmp)
        csv_prefix = tmp_dir / "locust"
        summary_path = tmp_dir / "summary.json"
        stdout_log_path = tmp_dir / "server_stdout.log"
        stderr_log_path = tmp_dir / "server_stderr.log"

        server_env = {
            **os.environ,
            **tokens,
            ENV_CORPUS_FILE: corpus_file,
            ENV_CACHE_MAX_ENTRIES: str(cache_max_entries),
        }
        server_memory: dict[str, float] | None = None
        # Redirect Uvicorn stdio to temp files (never unread pipes) to prevent pipe-buffer deadlock.
        with (
            stdout_log_path.open("w", encoding="utf-8") as stdout_handle,
            stderr_log_path.open("w", encoding="utf-8") as stderr_handle,
        ):
            server_proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "tests.load.server",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                ],
                cwd=ROOT,
                env=server_env,
                stdout=stdout_handle,
                stderr=stderr_handle,
            )
            try:
                _wait_for_health(server_proc, base_url, stderr_path=stderr_log_path)
                locust_env = {
                    **os.environ,
                    **tokens,
                    ENV_CORPUS_FILE: corpus_file,
                    ENV_SUMMARY_PATH: str(summary_path),
                    ENV_QUERY_MODE: query_mode,
                    ENV_WAIT_MIN: str(wait_min),
                    ENV_WAIT_MAX: str(wait_max),
                }
                locust_proc = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "locust",
                        "-f",
                        str(LOCUSTFILE_PATH),
                        "--headless",
                        "--host",
                        base_url,
                        "-u",
                        "3",
                        "-r",
                        "3",
                        "--run-time",
                        f"{duration_seconds}s",
                        "--csv",
                        str(csv_prefix),
                        "--only-summary",
                    ],
                    cwd=ROOT,
                    env=locust_env,
                    capture_output=True,
                    text=True,
                    timeout=duration_seconds + 45,
                    check=False,
                )
                server_memory = _read_process_memory_mb(server_proc.pid)
            finally:
                server_proc.terminate()
                try:
                    server_proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server_proc.kill()
                    server_proc.wait()

        after_hash = corpus_sha256(fixture_path)
        aggregated, endpoints = _parse_locust_stats_csv(tmp_dir / "locust_stats.csv")
        summary_data = (
            json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.is_file() else {}
        )
        audit = summary_data.get("audit", {})

        return {
            "basis": "OBSERVED",
            "mode": query_mode,
            "cache_max_entries": cache_max_entries,
            "concurrent_users": 3,
            "duration_seconds": duration_seconds,
            "locust_exit_code": locust_proc.returncode,
            "aggregated": aggregated,
            "endpoints": endpoints,
            "role_requests": audit.get("role_requests", {}),
            "rbac_leak_count": int(audit.get("leak_count", 0)),
            "rbac_leaks": audit.get("leaks", []),
            "contract_error_count": int(audit.get("contract_error_count", 0)),
            "contract_errors": audit.get("contract_errors", []),
            "server_memory": server_memory,
            "source_fixture_unchanged": before_hash == after_hash,
            "locust_stderr_tail": locust_proc.stderr.strip().splitlines()[-10:]
            if locust_proc.returncode != 0
            else [],
        }


def build_cost_and_live_llm_assumptions() -> dict[str, Any]:
    """Document transparent, explicitly labeled cost and live-LLM estimates (not observed)."""
    return {
        "basis": "ESTIMATED (NOT OBSERVED LOCALLY — full monthly sheet follows in Issue #17)",
        "live_llm_latency_budget_estimate": {
            "embedding_call_ms_est": "120–350 ms per query (gemini-embedding-001, 768 dims)",
            "generation_call_ms_est": (
                "1,200–3,500 ms per query (gemini-helium, thinking_level='low')"
            ),
            "end_to_end_live_query_p50_est": (
                "1.5–4.0 s (local RBAC + pgvector overhead is < 30 ms)"
            ),
        },
        "usage_assumptions": {
            "mvp_pilot_users": "3 concurrent active users (~15–25 CAVT staff total)",
            "monthly_queries_assumed": 3000,
            "avg_input_tokens_per_query": 2200,
            "avg_output_tokens_per_query": 400,
            "initial_corpus_records": 108,
            "projected_year1_records": 5000,
        },
        "component_cost_assumptions_usd_monthly": {
            "hosting_vm_cpu_only": {
                "spec": (
                    "2–4 vCPU, 4–8 GB RAM, 50 GB SSD (FastAPI + Streamlit + PostgreSQL/pgvector)"
                ),
                "estimated_usd_per_month": "25–60",
            },
            "gemini_api_inference_and_embeddings": {
                "models": (
                    "gemini-helium (thinking_level='low') + "
                    "gemini-embedding-001 (768d cached by content_hash)"
                ),
                "estimated_usd_per_month": (
                    "5–25 (depends on published Google AI / Vertex AI tier rates and query volume)"
                ),
            },
            "ocr_engine": {
                "engine": "Local Tesseract tessdata_fast (ara+eng) + PyMuPDF",
                "estimated_usd_per_month": (
                    "0 (open-source, runs on host CPU; optional cloud Vision OCR if upgraded in M2)"
                ),
            },
            "software_licenses": {
                "stack": "Python, FastAPI, Streamlit, PostgreSQL, pgvector, Locust, Tesseract",
                "estimated_usd_per_month": "0 (open-source licenses)",
            },
        },
    }


def run_full_t6_benchmark(
    *,
    duration_seconds: int = 15,
    pg_queries_per_user: int = 30,
) -> dict[str, Any]:
    """Execute the complete T6 capacity benchmark suite and return structured telemetry."""
    hardware = collect_hardware_specs()
    corpus = measure_corpus_stats(MVP_CORPUS_FILENAME)
    pdf_ocr = measure_pdf_and_ocr_workload()
    pgvector = measure_pgvector_concurrent_capacity(queries_per_user=pg_queries_per_user)
    locust_uncached = run_locust_http_benchmark(
        duration_seconds=duration_seconds,
        cache_max_entries=0,
        query_mode="uncached",
    )
    locust_mixed = run_locust_http_benchmark(
        duration_seconds=duration_seconds,
        cache_max_entries=512,
        query_mode="mixed",
    )
    estimates = build_cost_and_live_llm_assumptions()

    return {
        "hardware": hardware,
        "corpus": corpus,
        "pdf_ocr": pdf_ocr,
        "pgvector": pgvector,
        "locust_http_uncached": locust_uncached,
        "locust_http_mixed": locust_mixed,
        "estimates": estimates,
    }


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("value must be >= 1")
    return parsed


def _collect_benchmark_failures(report: dict[str, Any]) -> list[str]:
    """Return a list of fatal T6 invariant failures observed in ``report``."""
    failures: list[str] = []
    pg = report.get("pgvector", {})
    if int(pg.get("rbac_leak_count", 0)) > 0:
        failures.append(f"pgvector RBAC leaks: {pg.get('rbac_leak_count')}")
    if not pg.get("rbac_divergence_verified", False):
        failures.append("pgvector RBAC divergence check failed")
    if int(pg.get("min_rows_per_query", 0)) < 1:
        failures.append("pgvector returned 0 rows on at least one query")

    for key in ("locust_http_uncached", "locust_http_mixed"):
        run = report.get(key, {})
        if int(run.get("locust_exit_code", 1)) != 0:
            failures.append(f"{key} exited with code {run.get('locust_exit_code')}")
        if int(run.get("aggregated", {}).get("failures", 0)) > 0:
            failures.append(f"{key} had HTTP failures")
        if int(run.get("rbac_leak_count", 0)) > 0:
            failures.append(f"{key} detected RBAC leaks: {run.get('rbac_leak_count')}")
        if int(run.get("contract_error_count", 0)) > 0:
            failures.append(f"{key} detected contract errors: {run.get('contract_error_count')}")
        if not run.get("source_fixture_unchanged", False):
            failures.append(f"{key} mutated source corpus fixture")
    return failures


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--duration",
        type=_positive_int,
        default=15,
        help="Duration in seconds for each 3-user Locust HTTP run (>= 1, default: 15)",
    )
    parser.add_argument(
        "--pg-queries",
        type=_positive_int,
        default=30,
        help="RBAC pgvector queries executed per concurrent user (>= 1, default: 30)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional file path to write the JSON benchmark report",
    )
    args = parser.parse_args(argv)
    report = run_full_t6_benchmark(
        duration_seconds=args.duration,
        pg_queries_per_user=args.pg_queries,
    )
    rendered = json.dumps(report, indent=2, ensure_ascii=False)
    if args.output is not None:
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)

    failures = _collect_benchmark_failures(report)
    if failures:
        print(f"T6 benchmark failed invariants: {'; '.join(failures)}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
