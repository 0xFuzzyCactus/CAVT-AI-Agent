"""Development service probes. Document APIs will follow the reviewed contracts."""

import os

import psycopg
from fastapi import FastAPI, Response, status

from src.ingestion.ocr import languages_available

app = FastAPI(title="CAVT AI Documentation Officer", version="0.1.0")


def vector_ready() -> bool:
    host = os.environ.get("PGHOST")
    if not host:
        return False
    try:
        with psycopg.connect(
            host=host, port=5432, dbname="cavt", user="cavt_app", connect_timeout=2
        ) as connection:
            row = connection.execute(
                """SELECT '[1,2]'::vector <-> '[1,2]'::vector, rolsuper
                   FROM pg_roles WHERE rolname = current_user"""
            ).fetchone()
            return row == (0.0, False)
    except psycopg.Error:
        return False


@app.get("/health")
def health() -> dict[str, str]:
    """Check the process without contacting external dependencies."""
    return {"service": "cavt-api", "status": "ok"}


@app.get("/ready", responses={503: {"description": "A dependency is unavailable"}})
def ready(response: Response) -> dict[str, bool]:
    """Check pgvector as the application role and presence of both OCR language files."""
    checks = {"pgvector": vector_ready(), "ocr_data": languages_available()}
    if not all(checks.values()):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return checks
