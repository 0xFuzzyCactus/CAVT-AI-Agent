"""Server-verified session management and fail-closed identity resolution.

Client requests must never supply roles or access filters. Identity and roles
are resolved exclusively from server-verified opaque session tokens.
"""

from __future__ import annotations

import hmac
import os
import secrets
import threading
from collections.abc import Iterable
from dataclasses import dataclass

from src.api.schemas import ALLOWED_ROLES, RoleName

DEMO_TOKEN_ENV_VARS: dict[str, str] = {
    "staff": "CAVT_DEMO_STAFF_TOKEN",
    "manager": "CAVT_DEMO_MANAGER_TOKEN",
    "admin": "CAVT_DEMO_ADMIN_TOKEN",
}


@dataclass(frozen=True, slots=True)
class SessionUser:
    """Verified user identity and server-assigned roles."""

    user_id: str
    username: str
    roles: frozenset[RoleName]
    active: bool = True


class SessionStore:
    """In-memory server-side session registry with revocation and epoch tracking."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._sessions: dict[str, SessionUser] = {}
        self._user_epochs: dict[str, int] = {}

    def issue_session(
        self,
        *,
        user_id: str,
        username: str,
        roles: Iterable[RoleName],
        token: str | None = None,
    ) -> str:
        """Create a verified server-side session for the given user and roles."""
        validated_roles: list[RoleName] = []
        for role in roles:
            if role not in ALLOWED_ROLES:
                raise ValueError(f"Unsupported role: {role!r}")
            validated_roles.append(role)
        if not validated_roles:
            raise ValueError("Session must include at least one valid role (fail-closed)")

        session_token = token if token is not None else secrets.token_urlsafe(32)
        if not session_token.strip():
            raise ValueError("Session token must not be empty")

        with self._lock:
            self._sessions[session_token] = SessionUser(
                user_id=user_id,
                username=username,
                roles=frozenset(validated_roles),
                active=True,
            )
            self._user_epochs.setdefault(user_id, 0)
        return session_token

    def verify_token_with_epoch(self, token: str | None) -> tuple[SessionUser, int] | None:
        """Atomically resolve a session token and its current permission epoch (fail-closed)."""
        if not token or not token.strip():
            return None

        matched_user: SessionUser | None = None
        epoch = 0
        with self._lock:
            for stored_token, user in self._sessions.items():
                if hmac.compare_digest(stored_token, token):
                    matched_user = user
                    epoch = self._user_epochs.get(user.user_id, 0)
                    break

        if matched_user is None or not matched_user.active or not matched_user.roles:
            return None
        return matched_user, epoch

    def verify_token(self, token: str | None) -> SessionUser | None:
        """Resolve a session token using constant-time comparison (fail-closed)."""
        resolved = self.verify_token_with_epoch(token)
        return None if resolved is None else resolved[0]

    def revoke_session(self, token: str) -> bool:
        """Revoke a session token immediately and bump the user's permission epoch."""
        with self._lock:
            user = self._sessions.pop(token, None)
            if user is None:
                return False
            self._bump_epoch(user.user_id)
            return True

    def revoke_user_roles(self, user_id: str, roles_to_revoke: Iterable[RoleName]) -> None:
        """Remove specific roles from all active sessions of ``user_id`` immediately."""
        revoke_set = frozenset(roles_to_revoke)
        with self._lock:
            updated: dict[str, SessionUser] = {}
            for token, user in self._sessions.items():
                if user.user_id != user_id:
                    updated[token] = user
                    continue
                remaining = user.roles - revoke_set
                updated[token] = SessionUser(
                    user_id=user.user_id,
                    username=user.username,
                    roles=remaining,
                    active=bool(remaining),
                )
            self._sessions = updated
            self._bump_epoch(user_id)

    def permission_epoch(self, user_id: str) -> int:
        """Return the current permission revision for cache-scoping and invalidation."""
        with self._lock:
            return self._user_epochs.get(user_id, 0)

    def _bump_epoch(self, user_id: str) -> None:
        self._user_epochs[user_id] = self._user_epochs.get(user_id, 0) + 1


def extract_session_token(
    authorization: str | None,
    x_session_token: str | None,
) -> str | None:
    """Extract an opaque session token from ``Authorization: Bearer`` or ``X-Session-Token``."""
    if authorization:
        scheme, _, value = authorization.strip().partition(" ")
        if scheme.lower() == "bearer" and value.strip():
            return value.strip()
    if x_session_token and x_session_token.strip():
        return x_session_token.strip()
    return None


def create_default_demo_sessions(*, use_env: bool = True) -> tuple[SessionStore, dict[str, str]]:
    """Build a local demo session store with distinct staff, manager, and admin accounts.

    When ``use_env=True``, reads optional local demo tokens from environment
    variables (``CAVT_DEMO_STAFF_TOKEN``, ``CAVT_DEMO_MANAGER_TOKEN``,
    ``CAVT_DEMO_ADMIN_TOKEN``). Any unset role receives a fresh random token.
    Duplicate tokens across roles are rejected fail-closed.
    """
    env_tokens: dict[str, str | None] = {}
    for role, env_name in DEMO_TOKEN_ENV_VARS.items():
        raw = os.environ.get(env_name, "").strip() if use_env else ""
        env_tokens[role] = raw or None

    provided = [tok for tok in env_tokens.values() if tok is not None]
    if len(set(provided)) != len(provided):
        raise ValueError("Demo session tokens must be pairwise distinct across roles.")

    store = SessionStore()
    tokens = {
        "staff": store.issue_session(
            user_id="demo-staff",
            username="staff.demo",
            roles=("staff",),
            token=env_tokens["staff"],
        ),
        "manager": store.issue_session(
            user_id="demo-manager",
            username="manager.demo",
            roles=("manager",),
            token=env_tokens["manager"],
        ),
        "admin": store.issue_session(
            user_id="demo-admin",
            username="admin.demo",
            roles=("admin",),
            token=env_tokens["admin"],
        ),
    }
    return store, tokens
