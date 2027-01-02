"""Loopback-only FastAPI server harness for T6 concurrent load testing.

Binds strictly to ``127.0.0.1`` using the approved 108-record synthetic MVP corpus
(``data/fixtures/mvp_corpus.json``) and ephemeral server-verified session tokens
supplied via private process environment variables (never hardcoded).
"""

from __future__ import annotations

import argparse
import os
from collections.abc import Mapping

import uvicorn
from fastapi import FastAPI

from src.api.access import DEFAULT_MAX_CACHE_ENTRIES, AuthorizedRepository
from src.api.auth import SessionStore
from src.api.main import create_app
from src.api.reviews import ReviewService
from src.connectors.diwan import DiwanReadOnlyConnector
from src.connectors.shared_folders import SharedFoldersReadOnlyConnector
from tests.load.workloads import MVP_CORPUS_FILENAME

ENV_STAFF_TOKEN = "CAVT_LOAD_STAFF_TOKEN"
ENV_MANAGER_TOKEN = "CAVT_LOAD_MANAGER_TOKEN"
ENV_ADMIN_TOKEN = "CAVT_LOAD_ADMIN_TOKEN"
ENV_CORPUS_FILE = "CAVT_LOAD_CORPUS_FILE"
ENV_CACHE_MAX_ENTRIES = "CAVT_LOAD_CACHE_MAX_ENTRIES"


def _require_token(env: Mapping[str, str], key: str) -> str:
    value = env.get(key, "").strip()
    if not value:
        raise ValueError(f"Missing required ephemeral session token environment variable: {key}")
    return value


def build_load_app(env: Mapping[str, str] | None = None) -> FastAPI:
    """Build a FastAPI app configured for T6 concurrent capacity measurement."""
    source_env = os.environ if env is None else env
    staff_token = _require_token(source_env, ENV_STAFF_TOKEN)
    manager_token = _require_token(source_env, ENV_MANAGER_TOKEN)
    admin_token = _require_token(source_env, ENV_ADMIN_TOKEN)
    if len({staff_token, manager_token, admin_token}) != 3:
        raise ValueError("Ephemeral session tokens for staff, manager, and admin must be distinct")

    corpus_file = (
        source_env.get(ENV_CORPUS_FILE, MVP_CORPUS_FILENAME).strip() or MVP_CORPUS_FILENAME
    )
    raw_cache = source_env.get(
        ENV_CACHE_MAX_ENTRIES, str(DEFAULT_MAX_CACHE_ENTRIES)
    ).strip() or str(DEFAULT_MAX_CACHE_ENTRIES)
    max_cache_entries = int(raw_cache)

    store = SessionStore()
    store.issue_session(
        user_id="t6-staff",
        username="staff.t6",
        roles=("staff",),
        token=staff_token,
    )
    store.issue_session(
        user_id="t6-manager",
        username="manager.t6",
        roles=("manager",),
        token=manager_token,
    )
    store.issue_session(
        user_id="t6-admin",
        username="admin.t6",
        roles=("admin",),
        token=admin_token,
    )

    repository = AuthorizedRepository(
        connectors=(
            DiwanReadOnlyConnector(filename=corpus_file),
            SharedFoldersReadOnlyConnector(filename=corpus_file),
        ),
        max_cache_entries=max_cache_entries,
    )
    return create_app(
        session_store=store,
        repository=repository,
        review_service=ReviewService(),
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1", help="Loopback bind host")
    parser.add_argument("--port", type=int, required=True, help="Loopback TCP port")
    args = parser.parse_args(argv)
    if args.host not in ("127.0.0.1", "localhost"):
        raise SystemExit("T6 load test server must bind strictly to loopback (127.0.0.1).")

    app = build_load_app()
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
