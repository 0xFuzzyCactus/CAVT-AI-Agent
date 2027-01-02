"""Verify tracked repository files contain no secrets, credentials, or private artifacts.

Run automatically via ``make check`` and GitHub Actions (Task 14 / Issue #15).
Reports only file paths and rule names—never echoes matched secret values.
"""

from __future__ import annotations

import re
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FORBIDDEN_EXACT_NAMES = frozenset({".env", "secrets.toml"})
FORBIDDEN_SUFFIXES = (
    ".pem",
    ".key",
    ".pdf",
    ".docx",
    ".xlsx",
    ".pptx",
    ".traineddata",
    ".sqlite",
    ".sqlite3",
    ".dump",
    ".safetensors",
    ".gguf",
    ".pt",
)
FORBIDDEN_PREFIXES = (".local/", ".venv/", ".tools/", "models/", "indexes/")

SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private_key_block", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    (
        "github_token",
        re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"),
    ),
    ("openai_or_provider_key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
)

ENV_PLACEHOLDER_KEYS = frozenset(
    {
        "POSTGRES_PASSWORD",
        "CAVT_DB_PASSWORD",
        "CAVT_DEMO_STAFF_TOKEN",
        "CAVT_DEMO_MANAGER_TOKEN",
        "CAVT_DEMO_ADMIN_TOKEN",
        "GEMINI_API_KEY",
    }
)


def check_forbidden_path(rel_path: str) -> str | None:
    """Return a violation reason if a tracked path must never be committed to Git."""
    normalized = rel_path.replace("\\", "/")
    path = Path(normalized)
    name = path.name

    if name in FORBIDDEN_EXACT_NAMES:
        return f"forbidden credential file tracked: {normalized}"
    if name.startswith(".env.") and name != ".env.example":
        return f"forbidden environment file tracked: {normalized}"
    if any(normalized.startswith(prefix) for prefix in FORBIDDEN_PREFIXES):
        return f"forbidden local/generated directory tracked: {normalized}"
    if any(name.lower().endswith(suffix) for suffix in FORBIDDEN_SUFFIXES):
        return f"forbidden binary/private artifact tracked: {normalized}"
    return None


def scan_text_content(rel_path: str, content: str) -> list[str]:
    """Scan a single text file for high-confidence secret leaks without echoing secrets."""
    violations: list[str] = []
    normalized = rel_path.replace("\\", "/")

    for rule_name, pattern in SECRET_PATTERNS:
        if pattern.search(content):
            violations.append(f"secret pattern ({rule_name}) detected in {normalized}")

    if Path(normalized).name == ".env.example":
        for line_num, raw_line in enumerate(content.splitlines(), start=1):
            stripped = raw_line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, _, value = stripped.partition("=")
            if key.strip() in ENV_PLACEHOLDER_KEYS and value.strip():
                violations.append(
                    f"non-empty secret placeholder for {key.strip()} in {normalized}:{line_num}"
                )

    return violations


def git_tracked_files(root: Path = ROOT) -> list[str]:
    """List all Git-tracked files relative to ``root``."""
    completed = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=root,
        check=True,
        capture_output=True,
    )
    raw = completed.stdout.decode("utf-8", errors="replace")
    return [entry for entry in raw.split("\0") if entry]


def scan_repository(root: Path = ROOT, *, tracked_files: Sequence[str] | None = None) -> list[str]:
    """Verify tracked files contain no forbidden paths or committed secret patterns."""
    files = list(tracked_files) if tracked_files is not None else git_tracked_files(root)
    violations: list[str] = []

    for rel_path in files:
        path_violation = check_forbidden_path(rel_path)
        if path_violation is not None:
            violations.append(path_violation)
            continue

        full_path = root / rel_path
        if not full_path.is_file():
            continue
        raw_bytes = full_path.read_bytes()
        if b"\x00" in raw_bytes:
            continue
        text = raw_bytes.decode("utf-8", errors="replace")
        violations.extend(scan_text_content(rel_path, text))

    return violations


def main() -> int:
    violations = scan_repository(ROOT)
    if violations:
        print("Repository hygiene check failed:", file=sys.stderr)
        for item in violations:
            print(f"  - {item}", file=sys.stderr)
        return 1
    print("Repository hygiene check passed (no secrets or forbidden artifacts tracked).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
