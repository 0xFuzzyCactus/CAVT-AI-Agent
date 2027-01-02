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
from src.api.reviews import (
    DuplicateActionError,
    ReviewConfirmationRequiredError,
    ReviewerForbiddenError,
    ReviewService,
    ReviewTargetUnavailableError,
)
from src.api.schemas import (
    ErrorResponse,
    QueryRequest,
    QueryResponse,
    ReviewAuditRecord,
    ReviewDecisionRequest,
    SourceDocumentResponse,
)
from src.connectors.diwan import DiwanReadOnlyConnector
from src.connectors.shared_folders import SharedFoldersReadOnlyConnector
from src.ingestion.ocr import languages_available

DEFAULT_LIVE_CORPUS_FILE = "mvp_corpus.json"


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


def get_review_service(request: Request) -> ReviewService:
    """Return the application's simulated human review and audit service."""
    return request.app.state.review_service


def require_session_with_epoch(
    store: Annotated[SessionStore, Depends(get_session_store)],
    authorization: Annotated[str | None, Header()] = None,
    x_session_token: Annotated[str | None, Header(alias="X-Session-Token")] = None,
) -> tuple[SessionUser, int]:
    """Atomically resolve and verify the caller's session and permission epoch."""
    token = extract_session_token(authorization, x_session_token)
    resolved = store.verify_token_with_epoch(token)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=ErrorResponse(
                error_code="unauthorized",
                message="A valid server-verified session is required.",
            ).model_dump(),
        )
    return resolved


def require_session(
    session_with_epoch: Annotated[tuple[SessionUser, int], Depends(require_session_with_epoch)],
) -> SessionUser:
    """Resolve and verify the caller's server-side session token."""
    return session_with_epoch[0]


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
    review_service: ReviewService | None = None,
) -> FastAPI:
    """Construct the FastAPI application with injectable auth, connectors, and review services."""
    application = FastAPI(title="CAVT AI Documentation Officer", version="0.3.0")

    if session_store is None:
        default_store, demo_tokens = create_default_demo_sessions()
        application.state.session_store = default_store
        application.state.demo_tokens = demo_tokens
    else:
        application.state.session_store = session_store
        application.state.demo_tokens = {}

    if repository is not None:
        application.state.repository = repository
    else:
        corpus_file = (
            os.environ.get("CAVT_CORPUS_FILE", DEFAULT_LIVE_CORPUS_FILE).strip()
            or DEFAULT_LIVE_CORPUS_FILE
        )
        application.state.repository = AuthorizedRepository(
            connectors=(
                DiwanReadOnlyConnector(filename=corpus_file),
                SharedFoldersReadOnlyConnector(filename=corpus_file),
            ),
            enable_live_agent=True,
        )
    application.state.review_service = (
        review_service if review_service is not None else ReviewService()
    )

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
        session_with_epoch: Annotated[tuple[SessionUser, int], Depends(require_session_with_epoch)],
        repo: Annotated[AuthorizedRepository, Depends(get_repository)],
    ) -> QueryResponse:
        """Query authorized DIWAN and Shared Folders records for the verified session."""
        session, epoch = session_with_epoch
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

    @application.post(
        "/reviews",
        response_model=ReviewAuditRecord,
        responses={
            401: {"model": ErrorResponse, "description": "Authentication required"},
            403: {"model": ErrorResponse, "description": "Reviewer role required"},
            404: {"model": ErrorResponse, "description": "Record unavailable"},
            409: {"model": ErrorResponse, "description": "Action already recorded"},
        },
    )
    def submit_review(
        payload: ReviewDecisionRequest,
        session: Annotated[SessionUser, Depends(require_session)],
        repo: Annotated[AuthorizedRepository, Depends(get_repository)],
        reviews: Annotated[ReviewService, Depends(get_review_service)],
    ) -> ReviewAuditRecord:
        """Record an authorized, explicitly confirmed simulated human review decision."""
        try:
            return reviews.submit_review(session, payload, repo)
        except ReviewerForbiddenError as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=ErrorResponse(
                    error_code="access_denied",
                    message="Reviewer role is required for human approval actions.",
                ).model_dump(),
            ) from exc
        except ReviewConfirmationRequiredError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=ErrorResponse(
                    error_code="invalid_request",
                    message="Explicit human confirmation is required.",
                ).model_dump(),
            ) from exc
        except ReviewTargetUnavailableError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=ErrorResponse(
                    error_code="not_found",
                    message="Requested record is unavailable.",
                ).model_dump(),
            ) from exc
        except DuplicateActionError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=ErrorResponse(
                    error_code="invalid_request",
                    message="Review action has already been recorded.",
                ).model_dump(),
            ) from exc

    @application.get(
        "/reviews/audit",
        response_model=list[ReviewAuditRecord],
        responses={
            401: {"model": ErrorResponse, "description": "Authentication required"},
            403: {"model": ErrorResponse, "description": "Reviewer role required"},
        },
    )
    def list_review_audit(
        session: Annotated[SessionUser, Depends(require_session)],
        repo: Annotated[AuthorizedRepository, Depends(get_repository)],
        reviews: Annotated[ReviewService, Depends(get_review_service)],
    ) -> list[ReviewAuditRecord]:
        """List simulated review audit entries visible under the reviewer's permissions."""
        try:
            return reviews.list_audit_records(session, repo)
        except ReviewerForbiddenError as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=ErrorResponse(
                    error_code="access_denied",
                    message="Reviewer role is required to inspect review audit logs.",
                ).model_dump(),
            ) from exc

    return application


app = create_app()
