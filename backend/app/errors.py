"""
Error types and handlers for the RepoAsk API.

WHAT: Structured error codes, AppError exception, and FastAPI exception handlers.
WHY: Every failure needs a code, message, hint, and request_id for diagnosability.
ALTERNATIVE REJECTED: Plain HTTPException — no codes, no hints, hides root cause from users.
FAILS WHEN: A new error type is added but not mapped to a status code here.
"""

import logging
from enum import Enum
from typing import Optional

logger = logging.getLogger("repoask")


class ErrorCode(str, Enum):
    """Every error the API can return."""
    DB_UNREACHABLE = "DB_UNREACHABLE"
    DB_NOT_PERSISTENT = "DB_NOT_PERSISTENT"
    REPO_NOT_FOUND = "REPO_NOT_FOUND"
    URL_INVALID = "URL_INVALID"
    EMBED_MISMATCH = "EMBED_MISMATCH"
    LLM_QUOTA = "LLM_QUOTA"
    LLM_TIMEOUT = "LLM_TIMEOUT"
    LLM_AUTH = "LLM_AUTH"
    LLM_BUDGET = "LLM_BUDGET"
    RATE_LIMITED = "RATE_LIMITED"
    CLONE_FAILED = "CLONE_FAILED"
    INTERNAL = "INTERNAL"


# Default HTTP status and hint per code
_CODE_META: dict[str, tuple[int, str]] = {
    ErrorCode.DB_UNREACHABLE: (503, "Check TURSO_DATABASE_URL and TURSO_AUTH_TOKEN on Render"),
    ErrorCode.DB_NOT_PERSISTENT: (503, "Database is local file on ephemeral disk; data will vanish on restart"),
    ErrorCode.REPO_NOT_FOUND: (404, "The repository has not been indexed yet"),
    ErrorCode.URL_INVALID: (400, "URL must be https://github.com/owner/repo"),
    ErrorCode.EMBED_MISMATCH: (409, "Re-index the repository to fix the embedding model mismatch"),
    ErrorCode.LLM_QUOTA: (429, "OpenRouter free-tier quota exceeded; wait or use a different key"),
    ErrorCode.LLM_TIMEOUT: (504, "The LLM provider did not respond in time; try again"),
    ErrorCode.LLM_AUTH: (502, "Check OPENROUTER_API_KEY on Render"),
    ErrorCode.LLM_BUDGET: (429, "Daily LLM call budget exhausted; resets at midnight UTC"),
    ErrorCode.RATE_LIMITED: (429, "Too many requests from this IP; slow down"),
    ErrorCode.CLONE_FAILED: (502, "Could not clone the repository; check that it exists and is public"),
    ErrorCode.INTERNAL: (500, "An internal error occurred"),
}


class AppError(Exception):
    """Structured application error with code, message, hint, and HTTP status."""

    def __init__(
        self,
        code: ErrorCode,
        message: str = "",
        hint: str = "",
        status: int = 0,
    ) -> None:
        default_status, default_hint = _CODE_META.get(code, (500, ""))
        self.code = code
        self.message = message or code.value.replace("_", " ").title()
        self.hint = hint or default_hint
        self.status = status or default_status
        super().__init__(self.message)

    def to_dict(self, request_id: str = "") -> dict:
        return {
            "error": {
                "code": self.code.value,
                "message": self.message,
                "hint": self.hint,
                "request_id": request_id,
            }
        }

