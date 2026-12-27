"""XSS-safe, reusable bilingual Streamlit UI components."""

from __future__ import annotations

import streamlit as st

from src.ui.api_client import CitationView, QueryOutcome
from src.ui.i18n import SOURCE_LABELS, STATUS_LABELS, UiLanguage, t
from src.ui.sanitize import escape_html

_STATUS_CSS_CLASS: dict[str, str] = {
    "approved": "cavt-pill-approved",
    "draft": "cavt-pill-draft",
    "superseded": "cavt-pill-superseded",
    "unknown": "cavt-pill-unknown",
}


def render_hero(lang: UiLanguage) -> None:
    """Render the institutional CAVT bilingual header banner."""
    st.markdown(
        f"""
        <div class="cavt-hero">
          <div class="cavt-eyebrow">{escape_html(t(lang, "eyebrow"))}</div>
          <h1>{escape_html(t(lang, "title"))}</h1>
          <p>{escape_html(t(lang, "subtitle"))}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_service_status(checks: dict[str, bool], lang: UiLanguage) -> None:
    """Render FastAPI, pgvector, and Tesseract readiness cards cleanly."""
    st.subheader(t(lang, "status_heading"))
    for label, available in [
        (t(lang, "service_fastapi"), bool(checks)),
        (t(lang, "service_pgvector"), checks.get("pgvector")),
        (t(lang, "service_ocr"), checks.get("ocr_data")),
    ]:
        with st.container(border=True, horizontal=True, vertical_alignment="center"):
            st.write(label)
            if available:
                st.badge(
                    t(lang, "ready_badge"),
                    color="green",
                    icon=":material/check_circle:",
                )
            else:
                st.badge(
                    t(lang, "unavailable_badge"),
                    color="red",
                    icon=":material/error:",
                )


def render_warnings(warnings: list[str], lang: UiLanguage) -> None:
    """Render grounding, conflict, or OCR reliability warnings."""
    if not warnings:
        return
    heading = escape_html(t(lang, "warnings_heading"))
    items = "".join(f"<li>{escape_html(w)}</li>" for w in warnings)
    st.markdown(
        f"""
        <div class="cavt-warning">
          <strong>{heading}</strong>
          <ul style="margin: 0.4rem 0 0 0; padding-inline-start: 1.2rem;">{items}</ul>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_answer_panel(outcome: QueryOutcome, lang: UiLanguage) -> None:
    """Render the grounded answer card with escaped text, latency, and mode pill."""
    st.subheader(t(lang, "answer_heading"))

    if outcome.mode == "error":
        st.error(outcome.error_message or "")
        return

    render_warnings(outcome.warnings, lang)

    mode_class = "cavt-pill-preview" if outcome.mode == "contract_preview" else "cavt-pill-approved"
    mode_text = (
        t(lang, "mode_preview") if outcome.mode == "contract_preview" else t(lang, "mode_live")
    )
    latency_text = f"{t(lang, 'latency_label')}: {outcome.latency_ms:.0f} ms"

    st.markdown(
        f"""
        <div class="cavt-card">
          <div class="cavt-answer-body">{escape_html(outcome.answer)}</div>
          <div class="cavt-meta-row">
            <span class="cavt-pill {mode_class}">{escape_html(mode_text)}</span>
            <span class="cavt-pill cavt-pill-latency">{escape_html(latency_text)}</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_citations_panel(citations: list[CitationView], lang: UiLanguage) -> None:
    """Render verifiable source citation cards with status and provenance badges."""
    st.subheader(t(lang, "citations_heading"))

    if not citations:
        st.info(t(lang, "no_citations"))
        return

    for idx, citation in enumerate(citations, start=1):
        status_key = citation.status if citation.status in _STATUS_CSS_CLASS else "unknown"
        status_css = _STATUS_CSS_CLASS[status_key]
        status_label = STATUS_LABELS[lang].get(status_key, status_key)
        source_label = SOURCE_LABELS[lang].get(citation.source, citation.source)
        page_display = str(citation.page) if citation.page is not None else "—"

        st.markdown(
            f"""
            <div class="cavt-citation">
              <div class="cavt-citation-header">
                <span class="cavt-pill cavt-pill-source">[{idx}] {escape_html(source_label)}</span>
                <span class="cavt-pill {status_css}">{escape_html(status_label)}</span>
              </div>
              <div class="cavt-citation-grid">
                <div><strong>{escape_html(t(lang, "doc_id_label"))}:</strong>
                  {escape_html(citation.document_id)}</div>
                <div><strong>{escape_html(t(lang, "ref_label"))}:</strong>
                  {escape_html(citation.source_ref)}</div>
                <div><strong>{escape_html(t(lang, "page_label"))}:</strong>
                  {escape_html(page_display)}</div>
                <div><strong>{escape_html(t(lang, "status_label"))}:</strong>
                  {escape_html(status_label)}</div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )


def render_footer(lang: UiLanguage) -> None:
    """Render the read-only governance and server-side RBAC reminder."""
    st.markdown(
        f'<div class="cavt-footer">{escape_html(t(lang, "safeguard_footer"))}</div>',
        unsafe_allow_html=True,
    )
