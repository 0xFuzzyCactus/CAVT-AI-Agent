"""Bilingual Arabic (RTL) and English (LTR) UI strings and domain labels."""

from __future__ import annotations

from typing import Literal

UiLanguage = Literal["ar", "en"]

LANGUAGE_OPTIONS: dict[UiLanguage, str] = {
    "ar": "العربية (RTL)",
    "en": "English (LTR)",
}

TRANSLATIONS: dict[UiLanguage, dict[str, str]] = {
    "ar": {
        "page_title": "CAVT · موظف التوثيق الذكي",
        "eyebrow": "CAVT × SCHOOL 42  •  طبقة الذكاء الاصطناعي للقراءة فقط",
        "title": "موظف التوثيق الذكي",
        "subtitle": (
            "بحث ثنائي اللغة مدعوم بالأدلة والاستشهادات عبر ديوان والمجلدات المشتركة "
            "مع تطبيق الصلاحيات قبل الاسترجاع."
        ),
        "lang_label": "لغة الواجهة والاتجاه",
        "status_heading": "حالة الخدمات والمصادر",
        "refresh_button": "Refresh status  ·  تحديث الحالة",
        "ready_badge": "Ready  ·  جاهز",
        "unavailable_badge": "Unavailable  ·  غير متاح",
        "quick_prompts_label": "سيناريوهات سريعة للاختبار",
        "chat_placeholder": "اسأل بالعربية أو الإنجليزية عن الإجراءات أو الاتفاقيات...",
        "answer_heading": "الإجابة المدعومة بالأدلة",
        "citations_heading": "المصادر والاستشهادات",
        "no_query_hint": (
            "اختر سيناريو سريعاً أو اكتب سؤالك في شريط البحث أدناه لعرض الإجابة والمصادر الموثّقة."
        ),
        "no_citations": "لا توجد استشهادات مصرح بعرضها لهذا السؤال.",
        "warnings_heading": "تنبيهات التحقق والموثوقية",
        "latency_label": "زمن الاستجابة",
        "mode_live": "متصل بـ FastAPI",
        "mode_preview": "عرض تجريبي وفق العقد (بانتظار ربط POST /query)",
        "source_label": "المصدر",
        "ref_label": "المرجع",
        "page_label": "الصفحة",
        "doc_id_label": "معرّف الوثيقة",
        "status_label": "الحالة",
        "safeguard_footer": (
            "تبقى أنظمة DIWAN والمجلدات المشتركة مراجع رسمية للقراءة فقط. "
            "لا تُرسل الواجهة أي صلاحيات مستخدم؛ يتم التحقق من الهوية والصلاحيات على الخادم."
        ),
        "filing_heading": "اقتراح التصنيف (يتطلب مراجعة بشرية)",
        "service_fastapi": "FastAPI",
        "service_pgvector": "PostgreSQL + pgvector",
        "service_ocr": "Tesseract  ·  العربية والإنجليزية",
    },
    "en": {
        "page_title": "CAVT · AI Documentation Officer",
        "eyebrow": "CAVT × SCHOOL 42  •  READ-ONLY EVIDENCE AI LAYER",
        "title": "AI Documentation Officer",
        "subtitle": (
            "Bilingual, citation-backed search across DIWAN and Shared Folders "
            "with pre-retrieval RBAC enforcement."
        ),
        "lang_label": "Interface Language & Direction",
        "status_heading": "Service & Index Readiness",
        "refresh_button": "Refresh status  ·  تحديث الحالة",
        "ready_badge": "Ready  ·  جاهز",
        "unavailable_badge": "Unavailable  ·  غير متاح",
        "quick_prompts_label": "Quick Evaluation Scenarios",
        "chat_placeholder": "Ask in Arabic or English about procedures, agreements, or filing...",
        "answer_heading": "Grounded Answer",
        "citations_heading": "Sources & Citations",
        "no_query_hint": (
            "Select a quick scenario or enter a question below to inspect the grounded "
            "answer and source citations."
        ),
        "no_citations": "No authorized citations available for this query.",
        "warnings_heading": "Grounding & Reliability Warnings",
        "latency_label": "Response Time",
        "mode_live": "Live FastAPI",
        "mode_preview": "Contract Preview Mode (awaiting POST /query)",
        "source_label": "Source",
        "ref_label": "Reference",
        "page_label": "Page",
        "doc_id_label": "Document ID",
        "status_label": "Status",
        "safeguard_footer": (
            "DIWAN and Shared Folders remain read-only systems of record. "
            "The UI never transmits user roles; authorization is enforced server-side."
        ),
        "filing_heading": "Filing Suggestion (Human Review Required)",
        "service_fastapi": "FastAPI",
        "service_pgvector": "PostgreSQL + pgvector",
        "service_ocr": "Tesseract  ·  Arabic & English",
    },
}

STATUS_LABELS: dict[UiLanguage, dict[str, str]] = {
    "ar": {
        "approved": "معتمد · Approved",
        "draft": "مسودة · Draft",
        "superseded": "ملغى · Superseded",
        "unknown": "غير محدد · Unknown",
    },
    "en": {
        "approved": "Approved",
        "draft": "Draft",
        "superseded": "Superseded",
        "unknown": "Unknown Status",
    },
}

SOURCE_LABELS: dict[UiLanguage, dict[str, str]] = {
    "ar": {
        "DIWAN": "ديوان · DIWAN",
        "SHARED_FOLDERS": "المجلدات المشتركة · Shared Folders",
    },
    "en": {
        "DIWAN": "DIWAN",
        "SHARED_FOLDERS": "Shared Folders",
    },
}

SAMPLE_PROMPTS: dict[UiLanguage, list[str]] = {
    "ar": [
        "ما أحدث إجراء مشتريات معتمد؟",
        "أين يجب حفظ تقرير التدريب المهني؟",
        "ما هي المراسلات التي تحتاج إلى متابعة؟",
    ],
    "en": [
        "What is the latest approved procurement procedure?",
        "Where should a vocational training report be filed?",
        "Which correspondence items need follow-up?",
    ],
}


def direction_for(lang: UiLanguage) -> Literal["rtl", "ltr"]:
    """Return CSS text direction for the selected UI language."""
    return "rtl" if lang == "ar" else "ltr"


def t(lang: UiLanguage, key: str) -> str:
    """Translate a UI key with safe fallback."""
    return TRANSLATIONS[lang].get(key, TRANSLATIONS["en"].get(key, key))
