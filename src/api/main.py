"""FastAPI service with health/readiness probes and RBAC-enforced document APIs."""

from __future__ import annotations

import os
from typing import Annotated

import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse

from src.api.access import AuthorizedRepository
from src.api.auth import (
    SessionStore,
    SessionUser,
    create_default_demo_sessions,
    extract_session_token,
)
from src.api.schemas import (
    ErrorResponse,
    QueryRequest,
    QueryResponse,
    SourceDocumentResponse,
)
from src.ingestion.ocr import languages_available


def vector_ready() -> bool:
    """Verify pgvector connectivity as the non-superuser ``cavt_app`` role."""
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


def get_session_store(request: Request) -> SessionStore:
    """Return the application's server-verified session store."""
    return request.app.state.session_store


def get_repository(request: Request) -> AuthorizedRepository:
    """Return the application's fail-closed authorized repository."""
    return request.app.state.repository


def require_session(
    store: Annotated[SessionStore, Depends(get_session_store)],
    authorization: Annotated[str | None, Header()] = None,
    x_session_token: Annotated[str | None, Header(alias="X-Session-Token")] = None,
) -> SessionUser:
    """Resolve and verify the caller's server-side session token."""
    token = extract_session_token(authorization, x_session_token)
    user = store.verify_token(token)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=ErrorResponse(
                error_code="unauthorized",
                message="A valid server-verified session is required.",
            ).model_dump(),
        )
    return user


def health() -> dict[str, str]:
    """Check the process without contacting external dependencies."""
    return {"service": "cavt-api", "status": "ok"}


def ready(response: Response) -> dict[str, bool]:
    """Check pgvector as the application role and presence of both OCR language files."""
    checks = {"pgvector": vector_ready(), "ocr_data": languages_available()}
    if not all(checks.values()):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return checks


def create_app(
    *,
    session_store: SessionStore | None = None,
    repository: AuthorizedRepository | None = None,
) -> FastAPI:
    """Construct the FastAPI application with injectable auth and connector services."""
    application = FastAPI(title="CAVT AI Documentation Officer", version="0.2.0")

    if session_store is None:
        default_store, demo_tokens = create_default_demo_sessions()
        application.state.session_store = default_store
        application.state.demo_tokens = demo_tokens
    else:
        application.state.session_store = session_store
        application.state.demo_tokens = {}

    application.state.repository = repository if repository is not None else AuthorizedRepository()

    @application.exception_handler(HTTPException)
    async def _http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
        if isinstance(exc.detail, dict) and {"error_code", "message"} <= set(exc.detail):
            payload = ErrorResponse.model_validate(exc.detail)
        else:
            payload = ErrorResponse(
                error_code="invalid_request" if exc.status_code < 500 else "internal_error",
                message="Request could not be completed.",
            )
        return JSONResponse(status_code=exc.status_code, content=payload.model_dump())

    application.add_api_route("/health", health, methods=["GET"])
    application.add_api_route(
        "/ready",
        ready,
        methods=["GET"],
        responses={503: {"description": "A dependency is unavailable"}},
    )

    @application.post(
        "/query",
        response_model=QueryResponse,
        responses={
            401: {"model": ErrorResponse, "description": "Authentication required"},
        },
    )
    def query_documents(
        payload: QueryRequest,
        session: Annotated[SessionUser, Depends(require_session)],
        store: Annotated[SessionStore, Depends(get_session_store)],
        repo: Annotated[AuthorizedRepository, Depends(get_repository)],
    ) -> QueryResponse:
        """Query authorized DIWAN and Shared Folders records for the verified session."""
        epoch = store.permission_epoch(session.user_id)
        return repo.answer_authorized_query(session, payload, auth_epoch=epoch)

    @application.get(
        "/documents/{document_id}",
        response_model=SourceDocumentResponse,
        responses={
            401: {"model": ErrorResponse, "description": "Authentication required"},
            404: {"model": ErrorResponse, "description": "Record unavailable"},
        },
    )
    def open_document(
        document_id: str,
        session: Annotated[SessionUser, Depends(require_session)],
        repo: Annotated[AuthorizedRepository, Depends(get_repository)],
    ) -> SourceDocumentResponse:
        """Open a cited source record after re-checking current session permissions."""
        doc = repo.get_authorized_document(session, document_id)
        if doc is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=ErrorResponse(
                    error_code="not_found",
                    message="Requested record is unavailable.",
                ).model_dump(),
            )
        return doc

    return application


app = create_app()
