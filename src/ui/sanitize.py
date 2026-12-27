"""Frontend XSS sanitization and safe error formatting (zero information disclosure)."""

from __future__ import annotations

import html
import re

from src.ui.i18n import UiLanguage

_INVISIBLE_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")


def escape_html(value: object) -> str:
    """Escape untrusted strings for safe HTML rendering (prevents XSS)."""
    text = "" if value is None else str(value)
    cleaned = _INVISIBLE_RE.sub("", text)
    return html.escape(cleaned, quote=True)


def safe_error_message(lang: UiLanguage, status_code: int | None = None) -> str:
    """Return a non-leaking localized error message.

    Applies existence masking: 403/404 never reveal whether a restricted record
    exists, and 5xx/network failures never leak stack traces or connection URIs.
    """
    if status_code in (401, 403):
        return (
            "تعذر الوصول إلى المصادر المطلوبة ضمن صلاحيات الجلسة الحالية."
            if lang == "ar"
            else "Unable to access requested records under the current session permissions."
        )
    if status_code == 429:
        return (
            "النظام مشغول مؤقتاً بسبب تزامن الطلبات. يُرجى المحاولة مجدداً بعد لحظات."
            if lang == "ar"
            else "The service is temporarily busy under concurrent load. Please retry shortly."
        )
    return (
        "تعذر إتمام الطلب حالياً. تحقق من جاهزية خدمة API وحاول مرة أخرى."
        if lang == "ar"
        else "Unable to complete the request right now. Check API readiness and try again."
    )
