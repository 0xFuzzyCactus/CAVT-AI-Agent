"""Deterministic synthetic 108-record corpus generator for CAVT MVP (Task 07 / #8).

Generates 100% synthetic, safe institutional records spanning DIWAN (54) and
SHARED_FOLDERS (54) across Arabic and English, covering:
- UC1 / T1: Procurement procedure version lineage (superseded v2 < approved v3 < draft v4)
- UC2 / T2: Partner X agreement minutes, correspondence, and an intentional contradiction pair
- UC3 / T4: Documentation Classification Guide rules and sample training reports
- UC4: Pending follow-up correspondence items (confirmed pending + uncertain/unknown status)
- T3: Multi-tier RBAC restricted records (manager/admin and admin-only)
- Arabic OCR: High-quality and degraded scanned Arabic records with explicit ``ocr_quality``
"""

from __future__ import annotations

import datetime
import json
from pathlib import Path

from src.ingestion.loaders import DEFAULT_FIXTURES_DIR, load_document_fixtures
from src.ingestion.pdf_parser import create_native_pdf, create_scanned_pdf
from src.ingestion.schemas import DocumentRecord, DocumentStatus, LanguageCode, RoleName, SourceName


def _record(
    *,
    doc_id: str,
    title: str,
    source: SourceName,
    source_ref: str,
    language: LanguageCode,
    department: str,
    status: DocumentStatus,
    version: int,
    family_id: str,
    date: str,
    access_roles: list[RoleName],
    page: int,
    text: str,
    ocr_quality: float | None = None,
) -> DocumentRecord:
    return DocumentRecord(
        id=doc_id,
        title=title,
        source=source,
        source_ref=source_ref,
        language=language,
        department=department,
        status=status,
        version=version,
        family_id=family_id,
        date=date,
        access_roles=access_roles,
        page=page,
        text=text,
        ocr_quality=ocr_quality,
    )


def build_mvp_corpus() -> list[DocumentRecord]:
    """Build the validated 108-record synthetic MVP corpus (54 DIWAN, 54 SHARED_FOLDERS)."""
    # Start with the 8 verified Task 02 baseline fixtures (4 DIWAN, 4 SHARED_FOLDERS).
    records: list[DocumentRecord] = list(load_document_fixtures("initial_samples.json"))

    # --- Core Use Case & Safeguard Showcase Records (DOC-009 to DOC-020) ---
    showcase: list[DocumentRecord] = [
        # UC2 / T2: Partner X institutional agreement (3 dated records + 1 intentional conflict)
        _record(
            doc_id="DOC-009",
            title="مذكرة تفاهم الشراكة التدريبية مع الشريك X (Partner X) - النسخة المعتمدة",
            source="DIWAN",
            source_ref="DIWAN-2026-PX-009",
            language="ar",
            department="Partnerships",
            status="approved",
            version=2,
            family_id="PARTNER-X-2026",
            date="2026-04-18",
            access_roles=["staff", "manager", "admin"],
            page=2,
            text=(
                "اتفق مركز CAVT مع الشريك X (Partner X) رسمياً بتاريخ 2026-04-18 على إطلاق "
                "برنامج تدريب مهني مشترك لمدة 6 أشهر يستوعب 45 متدرباً في مسارات الأتمتة "
                "والذكاء الاصطناعي التطبيقي، مع التزام الشريك بتوفير 3 مختبرات ومشرفين فنيين."
            ),
        ),
        _record(
            doc_id="DOC-010",
            title="Partner X Joint Steering Committee Minutes - Cohort & Milestone Decisions",
            source="SHARED_FOLDERS",
            source_ref="SF-PX-MINUTES-010",
            language="en",
            department="Partnerships",
            status="approved",
            version=1,
            family_id="PARTNER-X-2026",
            date="2026-05-04",
            access_roles=["staff", "manager", "admin"],
            page=3,
            text=(
                "Steering Committee Meeting Minutes with Partner X (2026-05-04): "
                "Confirmed 45 trainee seats for Cohort 1, curriculum sign-off due 2026-06-01, "
                "and quarterly quality audits led jointly by CAVT Quality Assurance."
            ),
        ),
        _record(
            doc_id="DOC-011",
            title="مراسلة أولية غير محدثة حول عدد مقاعد الشريك X (تعارض مع المحضر المعتمد)",
            source="DIWAN",
            source_ref="DIWAN-2026-PX-CONFLICT-011",
            language="ar",
            department="Partnerships",
            status="draft",
            version=1,
            family_id="PARTNER-X-2026",
            date="2026-03-28",
            access_roles=["staff", "manager", "admin"],
            page=1,
            text=(
                "مسودة مراسلة أولية مقترحة قبل التفاوض النهائي مع الشريك X، تشير إلى استيعاب "
                "30 متدرباً فقط بدلاً من 45 متدرباً وبمدة 4 أشهر. يوجد تعارض مباشر بين هذه "
                "المسودة والمذكرة المعتمدة DOC-009 ومحضر اللجنة DOC-010."
            ),
        ),
        # UC3 / T4: Training report needing filing classification + detailed guide rule
        _record(
            doc_id="DOC-012",
            title="تقرير التدريب المهني للدفعة الربيعية 2026 - مختبرات الذكاء التطبيقي",
            source="SHARED_FOLDERS",
            source_ref="SF-TRN-REP-012",
            language="ar",
            department="Training & Quality",
            status="draft",
            version=1,
            family_id="TRN-REP-2026-Q2",
            date="2026-06-02",
            access_roles=["staff", "manager", "admin"],
            page=1,
            text=(
                "تقرير تدريبي فصلي يلخص نسب إنجاز المتدربين ونتائج التقييم العملي في مختبرات "
                "التدريب المهني للربع الثاني 2026. يحتاج هذا التقرير إلى تصنيف واقتراح مجلد "
                "الحفظ الرسمي وفق البند GUIDE-SEC-3.2 من دليل التصنيف مع موافقة المراجع."
            ),
        ),
        # UC4: Pending follow-up correspondence items (confirmed pending + uncertain status)
        _record(
            doc_id="DOC-013",
            title="كتاب متابعة رسمي حول استكمال اعتماد مختبر الشبكات الصناعية",
            source="DIWAN",
            source_ref="DIWAN-2026-FU-013",
            language="ar",
            department="Quality Assurance",
            status="approved",
            version=1,
            family_id="FU-NET-2026",
            date="2026-05-29",
            access_roles=["staff", "manager", "admin"],
            page=1,
            text=(
                "متابعة معلّقة: يُرجى موافاة وحدة ضمان الجودة بتقرير معايرة أجهزة مختبر "
                "الشبكات الصناعية قبل تاريخ 2026-06-20. لم يرد رد رسمي حتى تاريخه وتحتاج "
                "المراسلة إلى متابعة فورية من قسم الصيانة والتجهيزات."
            ),
        ),
        _record(
            doc_id="DOC-014",
            title="Partner X Equipment Delivery Follow-Up - Uncertain Closure Status",
            source="DIWAN",
            source_ref="DIWAN-2026-FU-014",
            language="en",
            department="Partnerships",
            status="unknown",
            version=1,
            family_id="FU-PX-EQUIP-2026",
            date="2026-06-05",
            access_roles=["staff", "manager", "admin"],
            page=1,
            text=(
                "Follow-up item with uncertain closure status: Partner X shipped laboratory "
                "workstations under customs notice PX-882, but no receiving inspection sign-off "
                "has been archived yet. Status remains unconfirmed pending warehouse receipt."
            ),
        ),
        # Scanned Arabic documents: Clean high-confidence scan vs Degraded low-confidence scan
        _record(
            doc_id="DOC-015",
            title="تعميم إداري ممسوح ضوئياً (مسح واضح) حول أرشفة المراسلات الصادرة",
            source="DIWAN",
            source_ref="DIWAN-2026-SCAN-015",
            language="ar",
            department="Administration",
            status="approved",
            version=1,
            family_id="ARCH-CIRC-2026",
            date="2026-05-14",
            access_roles=["staff", "manager", "admin"],
            page=1,
            text=(
                "تعميم رسمي ممسوح ضوئياً بدقة عالية: تلتزم جميع الدوائر بتوثيق الرقم المرجعي "
                "الصادر عن الديوان وتاريخ الاعتماد في أعلى كل مراسلة قبل أرشفتها الرقمية."
            ),
            ocr_quality=0.92,
        ),
        _record(
            doc_id="DOC-016",
            title="مراسلة أرشيف ممسوحة ضوئياً بجودة منخفضة حول صيانة قاعات التدريب",
            source="DIWAN",
            source_ref="DIWAN-2026-SCAN-LOW-016",
            language="ar",
            department="Facilities",
            status="unknown",
            version=1,
            family_id="FAC-SCAN-2025",
            date="2025-12-11",
            access_roles=["staff", "manager", "admin"],
            page=1,
            text=(
                "نص مستخرج عبر OCR من مسح ضوئي منخفض الجودة ومائل: صيانة قاعات التدريب "
                "المبنى ب — بعض الأرقام والتواريخ غير واضحة بسبب ضعف دقة المسح الضوئي "
                "ويجب التحقق من النسخة الورقية الأصلية في الديوان."
            ),
            ocr_quality=0.46,
        ),
        # Additional restricted records across both sources for thorough T3 testing
        _record(
            doc_id="DOC-017",
            title="تقرير مراجعة الأجور والامتيازات الداخلية 2026 (مقيد للمديرين)",
            source="SHARED_FOLDERS",
            source_ref="SF-HR-CONF-017",
            language="ar",
            department="Human Resources",
            status="approved",
            version=1,
            family_id="HR-COMP-2026",
            date="2026-05-19",
            access_roles=["manager", "admin"],
            page=2,
            text=(
                "وثيقة موارد بشرية مقيدة الصلاحية (رمز السرية HR-SHIELD-2026). تتضمن جداول "
                "تقييم الأداء السنوي وحوافز الكوادر القيادية وممنوع عرضها لأدوار الموظفين."
            ),
        ),
        _record(
            doc_id="DOC-018",
            title="Executive Risk Register - Restricted Cybersecurity Controls (SEC-VAULT-9)",
            source="SHARED_FOLDERS",
            source_ref="SF-SEC-ADMIN-018",
            language="en",
            department="IT Security",
            status="approved",
            version=2,
            family_id="SEC-RISK-2026",
            date="2026-05-28",
            access_roles=["admin"],
            page=4,
            text=(
                "Admin-only restricted security register (code SEC-VAULT-9). Lists internal "
                "firewall segmentation exceptions and incident response escalation contacts."
            ),
        ),
        _record(
            doc_id="DOC-019",
            title="دليل تصنيف محاضر اللجان والمراسلات المالية - البند الرابع",
            source="SHARED_FOLDERS",
            source_ref="SF-GUIDE-2026-019",
            language="ar",
            department="Quality Assurance",
            status="approved",
            version=1,
            family_id="GUIDE-CLASS-001",
            date="2026-03-16",
            access_roles=["staff", "manager", "admin"],
            page=8,
            text=(
                "البند GUIDE-SEC-4.1 (محاضر الشراكات): القسم المسؤول Partnerships والمجلد "
                "المعتمد /Shared/Partnerships/Minutes/2026. البند GUIDE-SEC-4.2 (المراسلات "
                "التشغيلية): تُحفظ حسب القسم والسنة بعد مراجعة موظف التوثيق."
            ),
        ),
        _record(
            doc_id="DOC-020",
            title="Quarterly Vocational Curriculum Review Policy - Version 2",
            source="SHARED_FOLDERS",
            source_ref="SF-ACAD-POL-020",
            language="en",
            department="Academic Affairs",
            status="approved",
            version=2,
            family_id="ACAD-CURR-001",
            date="2026-04-25",
            access_roles=["staff", "manager", "admin"],
            page=3,
            text=(
                "Approved Version 2 of the Vocational Curriculum Review Policy mandates "
                "industry advisory board feedback every six months and alignment with "
                "competency-based assessment rubrics across all technical tracks."
            ),
        ),
    ]
    records.extend(showcase)

    # --- Structured Expansion Records (DOC-021 to DOC-108 = 88 records -> 108 total) ---
    # Balanced strictly: 44 DIWAN + 44 SHARED_FOLDERS -> total 54 DIWAN + 54 SHARED_FOLDERS.
    departments_ar = [
        ("Procurement", "المشتريات"),
        ("Training & Quality", "التدريب والجودة"),
        ("Partnerships", "الشراكات"),
        ("Academic Affairs", "الشؤون الأكاديمية"),
        ("Facilities", "المرافق والتجهيزات"),
        ("Finance", "الشؤون المالية"),
    ]
    base_date = datetime.date(2025, 9, 1)

    for idx in range(21, 109):
        offset = idx - 21
        is_diwan = (offset % 2) == 0  # Exactly 44 DIWAN and 44 SHARED_FOLDERS
        source: SourceName = "DIWAN" if is_diwan else "SHARED_FOLDERS"
        dept_en, dept_ar = departments_ar[offset % len(departments_ar)]
        is_arabic = (offset % 5) in (0, 1, 2)  # ~60% Arabic, ~40% English
        lang: LanguageCode = "ar" if is_arabic else "en"

        # Deterministic mix of statuses & versions
        status_cycle: list[DocumentStatus] = [
            "approved",
            "approved",
            "approved",
            "draft",
            "superseded",
            "unknown",
        ]
        status = status_cycle[offset % len(status_cycle)]
        version = 2 if status == "approved" else (3 if status == "draft" else 1)

        # Include realistic RBAC distribution (~15% restricted)
        if offset % 11 == 0:
            roles: list[RoleName] = ["manager", "admin"]
        elif offset % 17 == 0:
            roles = ["admin"]
        else:
            roles = ["staff", "manager", "admin"]

        # Include realistic OCR quality annotations on a subset of scanned DIWAN Arabic records
        ocr_quality: float | None = None
        if is_diwan and is_arabic and (offset % 6 == 0):
            ocr_quality = 0.52 if (offset % 12 == 0) else 0.89

        doc_date = (base_date + datetime.timedelta(days=offset * 3)).isoformat()
        doc_id = f"DOC-{idx:03d}"
        source_ref = f"DIWAN-2026-{idx:03d}" if is_diwan else f"SF-2026-{idx:03d}"
        family_id = f"{dept_en[:4].upper().replace(' ', '')}-{(offset // 3) + 10:03d}"
        page = (offset % 6) + 1

        if lang == "ar":
            scan_note = (
                " (نسخة ممسوحة ضوئياً عبر OCR وتحتاج مراجعة بشرية للأرقام)"
                if ocr_quality is not None and ocr_quality < 0.65
                else ""
            )
            title = (
                f"سجل {dept_ar} رقم {idx:03d} - {'مراسلة رسمية' if is_diwan else 'وثيقة تشغيلية'}"
            )
            text = (
                f"وثيقة اصطناعية رقم {doc_id} صادرة عن قسم {dept_ar} ضمن مصدر {source} "
                f"بتاريخ {doc_date} وحالة اعتماد ({status}) للإصدار {version}. "
                f"تغطي إجراءات المتابعة والتوثيق المؤسسي ومعايير الجودة في CAVT{scan_note}."
            )
        else:
            title = (
                f"{dept_en} Record {idx:03d} - "
                f"{'Official Correspondence' if is_diwan else 'Operational Procedure'}"
            )
            text = (
                f"Synthetic institutional record {doc_id} owned by {dept_en} in {source}, "
                f"dated {doc_date}, status={status}, version={version}. "
                "Documents CAVT vocational operations, review checkpoints, and filing traceability."
            )

        records.append(
            _record(
                doc_id=doc_id,
                title=title,
                source=source,
                source_ref=source_ref,
                language=lang,
                department=dept_en,
                status=status,
                version=version,
                family_id=family_id,
                date=doc_date,
                access_roles=roles,
                page=page,
                text=text,
                ocr_quality=ocr_quality,
            )
        )

    return records


def write_mvp_fixtures(
    fixtures_dir: Path = DEFAULT_FIXTURES_DIR,
    *,
    include_pdfs: bool = False,
) -> dict[str, int]:
    """Write ``mvp_corpus.json`` (and optionally local PDF test fixtures outside Git)."""
    fixtures_dir.mkdir(parents=True, exist_ok=True)
    corpus = build_mvp_corpus()

    corpus_path = fixtures_dir / "mvp_corpus.json"
    corpus_path.write_text(
        json.dumps([r.model_dump() for r in corpus], ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    if include_pdfs:
        pdfs_dir = fixtures_dir / "pdfs"
        native_html = [
            "<div dir='rtl' lang='ar' style='font-size:16pt;line-height:1.7'>"
            "<h3>إجراءات المشتريات المعتمدة - الإصدار الثالث (DOC-001)</h3>"
            "<p>اعتُمد الإصدار الثالث من إجراءات المشتريات بتاريخ 2026-05-10 ليحل محل "
            "الإصدار الثاني الملغى. يُسمح بالشراء المباشر حتى 2500 دينار أردني.</p>"
            "</div>"
        ]
        scanned_html = [
            "<div dir='rtl' lang='ar' style='font-size:24pt;text-align:center;line-height:1.8'>"
            "<p>إجراءات المشتريات المعتمدة</p>"
            "<p>ديوان مركز التدريب المهني المتقدم 2026</p>"
            "</div>"
        ]
        create_native_pdf(pdfs_dir / "proc_v3_native_ar.pdf", native_html)
        create_scanned_pdf(pdfs_dir / "diwan_scan_clean_ar.pdf", scanned_html, degraded=False)
        create_scanned_pdf(pdfs_dir / "diwan_scan_degraded_ar.pdf", scanned_html, degraded=True)

    diwan_count = sum(1 for r in corpus if r.source == "DIWAN")
    shared_count = sum(1 for r in corpus if r.source == "SHARED_FOLDERS")
    return {
        "total": len(corpus),
        "DIWAN": diwan_count,
        "SHARED_FOLDERS": shared_count,
    }


if __name__ == "__main__":
    summary = write_mvp_fixtures()
    print(f"Generated MVP corpus: {summary}")
