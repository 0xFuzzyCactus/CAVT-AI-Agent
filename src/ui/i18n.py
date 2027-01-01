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
            "مع تطبيق الصلاحيات قبل الاسترجاع والمراجعة البشرية الصريحة."
        ),
        "lang_label": "لغة الواجهة والاتجاه",
        "session_heading": "جلسة الدخول الموثّقة",
        "session_token_label": "رمز الجلسة (Session Token)",
        "session_token_help": (
            "يُرسل الرمز في الترويسة فقط للتحقق من الهوية على الخادم؛ "
            "لا تُرسل الواجهة أي صلاحيات أو أدوار أبداً."
        ),
        "session_token_placeholder": "أدخل رمز الجلسة الصادر من الخادم...",
        "status_heading": "حالة الخدمات والمصادر",
        "refresh_button": "Refresh status  ·  تحديث الحالة",
        "ready_badge": "Ready  ·  جاهز",
        "unavailable_badge": "Unavailable  ·  غير متاح",
        "tab_search": "البحث والاستشهادات",
        "tab_filing": "مراجعة التصنيف (HITL)",
        "tab_audit": "سجل التدقيق",
        "quick_prompts_label": "سيناريوهات سريعة للاختبار (UC1–UC4)",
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
        "department_label": "القسم",
        "version_label": "الإصدار",
        "date_label": "التاريخ",
        "ocr_quality_label": "جودة المسح الضوئي (OCR)",
        "ocr_native": "وثيقة رقمية أصلية (بدون OCR)",
        "ocr_low_warning": "تحذير: جودة المسح الضوئي منخفضة؛ يُنصح بمراجعة النسخة الورقية الأصلية.",
        "inspect_heading": "فحص نص المصدر المصرّح به",
        "inspect_select_label": "اختر معرّف الوثيقة لفحصها عبر GET /documents/{id}",
        "inspect_submit": "فتح الوثيقة المصرّح بها",
        "filing_heading": "اقتراح التصنيف (يتطلب مراجعة بشرية)",
        "filing_source_live": "اقتراح مباشر من نتيجة البحث",
        "filing_source_contract": "مثال العقد المعتمد (contracts/response_filing.json)",
        "filing_category": "الفئة (Category)",
        "filing_owner": "القسم المسؤول (Owner Department)",
        "filing_folder": "المجلد المقترح (Folder)",
        "filing_tags": "الوسوم (Tags)",
        "filing_guide_ref": "مرجع دليل التصنيف (Guide Ref)",
        "filing_rationale": "مبرّر الاقتراح (Rationale)",
        "hitl_form_heading": "قرار المراجع البشري (Human-in-the-Loop)",
        "hitl_action_id": "معرّف الإجراء (Action ID)",
        "hitl_document_id": "معرّف الوثيقة (Document ID)",
        "hitl_decision_label": "اختر القرار",
        "hitl_override_section": "تعديل بيانات التصنيف (مطلوب عند اختيار التعديل Override)",
        "hitl_reason_label": "سبب القرار / ملاحظة المراجع",
        "hitl_reason_placeholder": "مثال: تعديل المجلد للربع الثاني بعد المراجعة البشرية",
        "hitl_confirm_label": (
            "أؤكد صراحةً هذا القرار كمراجع بشري مخوّل "
            "(إجراء محاكي فقط — لن يتم تعديل أو نقل الملفات الرسمية)."
        ),
        "hitl_submit": "تسجيل قرار المراجعة المحاكي",
        "hitl_confirm_required": (
            "التأكيد البشري الصريح مطلوب قبل تسجيل الموافقة أو التعديل (confirmed=true)."
        ),
        "hitl_override_required": "يُرجى تعبئة جميع حقول التعديل المطلوبة عند اختيار التعديل.",
        "audit_heading": "سجل التدقيق لقرارات المراجعة (Audit Trail)",
        "audit_fetch_submit": "تحديث سجل التدقيق من الخادم (GET /reviews/audit)",
        "audit_empty": "لا توجد قرارات مراجعة مسجّلة حتى الآن.",
        "audit_id_label": "معرّف التدقيق",
        "audit_actor_label": "المراجع (من الجلسة)",
        "audit_time_label": "وقت القرار (UTC)",
        "audit_simulated_badge": "إجراء محاكي فقط · Simulated",
        "audit_readonly_badge": "المصدر الأصلي لم يتغير · Source Modified: False",
        "safeguard_footer": (
            "تبقى أنظمة DIWAN والمجلدات المشتركة مراجع رسمية للقراءة فقط. "
            "لا تُرسل الواجهة أي صلاحيات مستخدم؛ يتم التحقق من الهوية والصلاحيات على الخادم."
        ),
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
            "with pre-retrieval RBAC enforcement and explicit human review."
        ),
        "lang_label": "Interface Language & Direction",
        "session_heading": "Verified Session",
        "session_token_label": "Session Token",
        "session_token_help": (
            "Sent in the Authorization header for server-side verification only; "
            "the UI never transmits client roles or permissions."
        ),
        "session_token_placeholder": "Enter server-issued session token...",
        "status_heading": "Service & Index Readiness",
        "refresh_button": "Refresh status  ·  تحديث الحالة",
        "ready_badge": "Ready  ·  جاهز",
        "unavailable_badge": "Unavailable  ·  غير متاح",
        "tab_search": "Search & Citations",
        "tab_filing": "Filing Review (HITL)",
        "tab_audit": "Audit Trail",
        "quick_prompts_label": "Quick Evaluation Scenarios (UC1–UC4)",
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
        "department_label": "Department",
        "version_label": "Version",
        "date_label": "Date",
        "ocr_quality_label": "OCR Scan Quality",
        "ocr_native": "Native digital record (no OCR)",
        "ocr_low_warning": "Warning: Low OCR scan quality; verify against the original record.",
        "inspect_heading": "Inspect Authorized Source Record",
        "inspect_select_label": "Select Document ID to inspect via GET /documents/{id}",
        "inspect_submit": "Open Authorized Record",
        "filing_heading": "Filing Suggestion (Human Review Required)",
        "filing_source_live": "Live suggestion from query response",
        "filing_source_contract": "Verified contract example (contracts/response_filing.json)",
        "filing_category": "Category",
        "filing_owner": "Owner Department",
        "filing_folder": "Target Folder",
        "filing_tags": "Tags",
        "filing_guide_ref": "Guide Reference",
        "filing_rationale": "Rationale",
        "hitl_form_heading": "Human Reviewer Decision (HITL)",
        "hitl_action_id": "Action ID",
        "hitl_document_id": "Document ID",
        "hitl_decision_label": "Decision",
        "hitl_override_section": "Override Filing Metadata (required when Override is selected)",
        "hitl_reason_label": "Reviewer Reason / Note",
        "hitl_reason_placeholder": "e.g. Updated Q2 subfolder after human review",
        "hitl_confirm_label": (
            "I explicitly confirm this decision as an authorized human reviewer "
            "(simulated action only — official records will NOT be modified or moved)."
        ),
        "hitl_submit": "Submit Simulated Review Decision",
        "hitl_confirm_required": (
            "Explicit human confirmation (confirmed=true) is required for approve or override."
        ),
        "hitl_override_required": "Please complete all required override fields.",
        "audit_heading": "Simulated Review Audit Trail",
        "audit_fetch_submit": "Refresh Audit Trail (GET /reviews/audit)",
        "audit_empty": "No review decisions recorded yet.",
        "audit_id_label": "Audit ID",
        "audit_actor_label": "Actor (Server-Verified)",
        "audit_time_label": "Decided At (UTC)",
        "audit_simulated_badge": "Simulated Only · True",
        "audit_readonly_badge": "Source Modified: False",
        "safeguard_footer": (
            "DIWAN and Shared Folders remain read-only systems of record. "
            "The UI never transmits user roles; authorization is enforced server-side."
        ),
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

DECISION_LABELS: dict[UiLanguage, dict[str, str]] = {
    "ar": {
        "approve": "موافقة (Approve)",
        "override": "تعديل الاقتراح (Override)",
        "reject": "رفض (Reject)",
    },
    "en": {
        "approve": "Approve as Suggested",
        "override": "Override & Edit Filing",
        "reject": "Reject Suggestion",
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
        "ما الذي تم الاتفاق عليه مع الشريك X؟",
        "أين يجب حفظ تقرير التدريب المهني؟",
        "ما هي المراسلات التي تحتاج إلى متابعة؟",
    ],
    "en": [
        "What is the latest approved procurement procedure?",
        "What was agreed with Partner X?",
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
