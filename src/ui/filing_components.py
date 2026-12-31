"""XSS-safe Human-in-the-Loop (HITL) filing review, source inspector, and audit UI components."""

from __future__ import annotations

from typing import Any

import streamlit as st

from src.ingestion.ocr import LOW_OCR_QUALITY_THRESHOLD
from src.ui.api_client import (
    AuditRecordView,
    ReviewDecisionType,
    SourceDocumentView,
    submit_review_decision,
)
from src.ui.i18n import DECISION_LABELS, SOURCE_LABELS, STATUS_LABELS, UiLanguage, t
from src.ui.sanitize import escape_html

_DECISION_CSS: dict[str, str] = {
    "approve": "cavt-pill-approved",
    "override": "cavt-pill-override",
    "reject": "cavt-pill-reject",
}

_STATUS_CSS: dict[str, str] = {
    "approved": "cavt-pill-approved",
    "draft": "cavt-pill-draft",
    "superseded": "cavt-pill-superseded",
    "unknown": "cavt-pill-unknown",
}


def render_source_document_card(doc: SourceDocumentView, lang: UiLanguage) -> None:
    """Render an opened authorized source record with OCR quality transparency."""
    status_key = doc.status if doc.status in _STATUS_CSS else "unknown"
    status_label = STATUS_LABELS[lang].get(status_key, status_key)
    source_label = SOURCE_LABELS[lang].get(doc.source, doc.source)
    page_text = str(doc.page) if doc.page is not None else "—"

    ocr_pill_html = ""
    low_ocr_banner = ""
    if doc.ocr_quality is None:
        ocr_pill_html = (
            f'<span class="cavt-pill cavt-pill-safe">{escape_html(t(lang, "ocr_native"))}</span>'
        )
    elif doc.ocr_quality < LOW_OCR_QUALITY_THRESHOLD:
        ocr_pill_html = (
            f'<span class="cavt-pill cavt-pill-draft">'
            f"{escape_html(t(lang, 'ocr_quality_label'))}: {doc.ocr_quality:.0%}</span>"
        )
        low_ocr_banner = (
            f'<div class="cavt-warning">{escape_html(t(lang, "ocr_low_warning"))}</div>'
        )
    else:
        ocr_pill_html = (
            f'<span class="cavt-pill cavt-pill-approved">'
            f"{escape_html(t(lang, 'ocr_quality_label'))}: {doc.ocr_quality:.0%}</span>"
        )

    st.markdown(
        f"""
        {low_ocr_banner}
        <div class="cavt-card">
          <div class="cavt-citation-header">
            <strong>{escape_html(doc.title)}</strong>
            <span class="cavt-pill {_STATUS_CSS[status_key]}">{escape_html(status_label)}</span>
          </div>
          <div class="cavt-citation-grid" style="margin-bottom: 0.7rem;">
            <div><strong>{escape_html(t(lang, "doc_id_label"))}:</strong>
              {escape_html(doc.id)}</div>
            <div><strong>{escape_html(t(lang, "source_label"))}:</strong>
              {escape_html(source_label)}</div>
            <div><strong>{escape_html(t(lang, "ref_label"))}:</strong>
              {escape_html(doc.source_ref)}</div>
            <div><strong>{escape_html(t(lang, "department_label"))}:</strong>
              {escape_html(doc.department)}</div>
            <div><strong>{escape_html(t(lang, "version_label"))}:</strong>
              v{escape_html(doc.version)} ({escape_html(doc.date)})</div>
            <div><strong>{escape_html(t(lang, "page_label"))}:</strong>
              {escape_html(page_text)}</div>
          </div>
          <div class="cavt-answer-body">{escape_html(doc.text)}</div>
          <div class="cavt-meta-row">{ocr_pill_html}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_filing_suggestion_card(
    suggestion: dict[str, Any],
    lang: UiLanguage,
    *,
    is_live: bool,
) -> None:
    """Render an XSS-escaped guide-backed filing recommendation card."""
    source_badge_text = (
        t(lang, "filing_source_live") if is_live else t(lang, "filing_source_contract")
    )
    source_badge_cls = "cavt-pill-approved" if is_live else "cavt-pill-preview"
    tags = suggestion.get("tags") or []
    tags_html = " ".join(
        f'<span class="cavt-pill cavt-pill-source">#{escape_html(tag)}</span>' for tag in tags
    )

    st.markdown(
        f"""
        <div class="cavt-filing-card">
          <div class="cavt-citation-header">
            <strong>{escape_html(t(lang, "filing_heading"))}</strong>
            <span class="cavt-pill {source_badge_cls}">{escape_html(source_badge_text)}</span>
          </div>
          <div class="cavt-citation-grid">
            <div><strong>{escape_html(t(lang, "filing_category"))}:</strong>
              {escape_html(suggestion.get("category", ""))}</div>
            <div><strong>{escape_html(t(lang, "filing_owner"))}:</strong>
              {escape_html(suggestion.get("owner_department", ""))}</div>
            <div><strong>{escape_html(t(lang, "filing_folder"))}:</strong>
              <code>{escape_html(suggestion.get("folder", ""))}</code></div>
            <div><strong>{escape_html(t(lang, "filing_guide_ref"))}:</strong>
              <code>{escape_html(suggestion.get("guide_ref", ""))}</code></div>
          </div>
          <div style="margin-top: 0.6rem; font-size: 0.88rem;">
            <strong>{escape_html(t(lang, "filing_rationale"))}:</strong>
            {escape_html(suggestion.get("rationale", ""))}
          </div>
          <div class="cavt-meta-row">{tags_html}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_audit_record_card(record: AuditRecordView, lang: UiLanguage) -> None:
    """Render an immutable simulated-review audit entry with read-only badges."""
    decision_cls = _DECISION_CSS.get(record.decision, "cavt-pill-unknown")
    decision_label = DECISION_LABELS[lang].get(record.decision, record.decision)

    applied_html = ""
    if record.applied_filing:
        applied_html = (
            f'<div style="margin-top: 0.5rem; font-size: 0.84rem; color: #334155;">'
            f"<strong>{escape_html(t(lang, 'filing_folder'))}:</strong> "
            f"<code>{escape_html(record.applied_filing.get('folder', ''))}</code>  •  "
            f"<strong>{escape_html(t(lang, 'filing_owner'))}:</strong> "
            f"{escape_html(record.applied_filing.get('owner_department', ''))}"
            f"</div>"
        )

    sim_badge = t(lang, "audit_simulated_badge") if record.simulated else "simulated=False"
    ro_badge = (
        t(lang, "audit_readonly_badge") if not record.source_modified else "source_modified=True"
    )

    st.markdown(
        f"""
        <div class="cavt-audit-card">
          <div class="cavt-citation-header">
            <span class="cavt-pill cavt-pill-source">
              {escape_html(t(lang, "audit_id_label"))}: {escape_html(record.audit_id)}
            </span>
            <span class="cavt-pill {decision_cls}">{escape_html(decision_label)}</span>
          </div>
          <div class="cavt-citation-grid">
            <div><strong>{escape_html(t(lang, "hitl_action_id"))}:</strong>
              {escape_html(record.action_id)}</div>
            <div><strong>{escape_html(t(lang, "doc_id_label"))}:</strong>
              {escape_html(record.document_id)}</div>
            <div><strong>{escape_html(t(lang, "audit_actor_label"))}:</strong>
              {escape_html(record.actor)}</div>
            <div><strong>{escape_html(t(lang, "audit_time_label"))}:</strong>
              {escape_html(record.decided_at)}</div>
          </div>
          {applied_html}
          <div class="cavt-meta-row">
            <span class="cavt-pill cavt-pill-safe">{escape_html(sim_badge)}</span>
            <span class="cavt-pill cavt-pill-approved">{escape_html(ro_badge)}</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_hitl_review_form(
    *,
    default_document_id: str,
    suggestion: dict[str, Any],
    lang: UiLanguage,
    api_url: str,
    session_token: str | None,
) -> None:
    """Render the Human-in-the-Loop approve/override/reject form with explicit confirmation."""
    st.subheader(t(lang, "hitl_form_heading"))

    default_tags = ", ".join(str(tag) for tag in (suggestion.get("tags") or []))
    action_counter = int(st.session_state.get("hitl_action_seq", 1))
    default_action_id = f"ACT-2026-{action_counter:04d}"

    with st.form("hitl_review_form", clear_on_submit=False):
        id_col, doc_col = st.columns(2)
        with id_col:
            action_id = st.text_input(
                t(lang, "hitl_action_id"),
                value=default_action_id,
                key="hitl_action_id",
            )
        with doc_col:
            document_id = st.text_input(
                t(lang, "hitl_document_id"),
                value=default_document_id,
                key="hitl_document_id",
            )

        decision: ReviewDecisionType = st.radio(
            label=t(lang, "hitl_decision_label"),
            options=("approve", "override", "reject"),
            format_func=lambda opt: DECISION_LABELS[lang][opt],
            horizontal=True,
            key="hitl_decision",
        )

        with st.expander(t(lang, "hitl_override_section"), expanded=True):
            c1, c2 = st.columns(2)
            with c1:
                ov_category = st.text_input(
                    t(lang, "filing_category"),
                    value=str(suggestion.get("category", "")),
                    key="hitl_ov_category",
                )
                ov_folder = st.text_input(
                    t(lang, "filing_folder"),
                    value=str(suggestion.get("folder", "")),
                    key="hitl_ov_folder",
                )
                ov_tags_raw = st.text_input(
                    t(lang, "filing_tags"),
                    value=default_tags,
                    key="hitl_ov_tags",
                )
            with c2:
                ov_owner = st.text_input(
                    t(lang, "filing_owner"),
                    value=str(suggestion.get("owner_department", "")),
                    key="hitl_ov_owner",
                )
                ov_guide_ref = st.text_input(
                    t(lang, "filing_guide_ref"),
                    value=str(suggestion.get("guide_ref", "")),
                    key="hitl_ov_guide_ref",
                )
                ov_rationale = st.text_input(
                    t(lang, "filing_rationale"),
                    value=str(suggestion.get("rationale", "")),
                    key="hitl_ov_rationale",
                )

        reason = st.text_input(
            t(lang, "hitl_reason_label"),
            placeholder=t(lang, "hitl_reason_placeholder"),
            key="hitl_reason",
        )

        confirmed = st.checkbox(
            t(lang, "hitl_confirm_label"),
            value=False,
            key="hitl_confirmed",
        )

        submitted = st.form_submit_button(t(lang, "hitl_submit"), type="primary")

    if submitted:
        override_payload: dict[str, Any] | None = None
        if decision == "override":
            parsed_tags = [tag.strip() for tag in ov_tags_raw.split(",") if tag.strip()]
            if not all(
                [
                    ov_category.strip(),
                    ov_owner.strip(),
                    ov_folder.strip(),
                    ov_guide_ref.strip(),
                    ov_rationale.strip(),
                ]
            ):
                st.warning(t(lang, "hitl_override_required"))
                return
            override_payload = {
                "category": ov_category.strip(),
                "owner_department": ov_owner.strip(),
                "folder": ov_folder.strip(),
                "tags": parsed_tags,
                "guide_ref": ov_guide_ref.strip(),
                "rationale": ov_rationale.strip(),
            }

        outcome = submit_review_decision(
            action_id=action_id,
            document_id=document_id,
            decision=decision,
            confirmed=confirmed,
            override=override_payload,
            reason=reason,
            language=lang,
            api_url=api_url,
            session_token=session_token,
        )
        st.session_state["last_review_outcome"] = outcome
        if outcome.record is not None:
            st.session_state["hitl_action_seq"] = action_counter + 1
            history: list[AuditRecordView] = list(st.session_state.get("local_audit_history", []))
            history.insert(0, outcome.record)
            st.session_state["local_audit_history"] = history

    last_review = st.session_state.get("last_review_outcome")
    if last_review is not None:
        if last_review.error_message:
            st.error(last_review.error_message)
        elif last_review.record is not None:
            render_audit_record_card(last_review.record, lang)
