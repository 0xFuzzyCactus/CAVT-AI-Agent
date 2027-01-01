"""Complete bilingual Arabic (RTL) / English (LTR) Streamlit demo interface (Task 11 / #12).

Calls FastAPI over HTTP exclusively (zero raw database/index access from the UI)
and never sends client-supplied roles or reviewer actors in request bodies.
"""

from __future__ import annotations

import streamlit as st

from src.ui.api_client import (
    AuditListOutcome,
    AuditRecordView,
    DocumentInspectOutcome,
    QueryOutcome,
    api_base_url,
    check_services,
    fetch_audit_log,
    load_filing_contract_example,
    open_authorized_document,
    submit_query,
)
from src.ui.components import (
    render_answer_panel,
    render_citations_panel,
    render_footer,
    render_hero,
    render_service_status,
)
from src.ui.filing_components import (
    render_audit_record_card,
    render_filing_suggestion_card,
    render_hitl_review_form,
    render_source_document_card,
)
from src.ui.i18n import LANGUAGE_OPTIONS, SAMPLE_PROMPTS, UiLanguage, t
from src.ui.theme import build_theme_css

st.set_page_config(
    page_title="CAVT · AI Documentation Officer",
    page_icon="📂",
    layout="wide",
)

if "ui_lang" not in st.session_state:
    st.session_state["ui_lang"] = "ar"
if "active_view" not in st.session_state:
    st.session_state["active_view"] = "search"
if "last_outcome" not in st.session_state:
    st.session_state["last_outcome"] = None
if "last_inspected_doc" not in st.session_state:
    st.session_state["last_inspected_doc"] = None
if "last_review_outcome" not in st.session_state:
    st.session_state["last_review_outcome"] = None
if "local_audit_history" not in st.session_state:
    st.session_state["local_audit_history"] = []
if "server_audit_outcome" not in st.session_state:
    st.session_state["server_audit_outcome"] = None

api_url = api_base_url()

with st.sidebar:
    selected_lang: UiLanguage = st.radio(
        label=t(st.session_state["ui_lang"], "lang_label"),
        options=("ar", "en"),
        format_func=lambda code: LANGUAGE_OPTIONS[code],
        horizontal=True,
        key="ui_lang",
    )
    st.divider()
    st.subheader(t(selected_lang, "session_heading"))
    session_token = st.text_input(
        t(selected_lang, "session_token_label"),
        type="password",
        placeholder=t(selected_lang, "session_token_placeholder"),
        help=t(selected_lang, "session_token_help"),
        key="session_token",
    )
    st.divider()
    # Preserve single readiness st.button on default view (verified by tests/test_environment.py).
    st.button(t(selected_lang, "refresh_button"), icon=":material/refresh:")
    service_checks = check_services(api_url)
    render_service_status(service_checks, selected_lang)

st.markdown(build_theme_css(selected_lang), unsafe_allow_html=True)
render_hero(selected_lang)

view_labels = {
    "search": t(selected_lang, "tab_search"),
    "filing": t(selected_lang, "tab_filing"),
    "audit": t(selected_lang, "tab_audit"),
}
active_view = st.segmented_control(
    label="Workspace",
    options=("search", "filing", "audit"),
    format_func=lambda key: view_labels[key],
    default="search",
    selection_mode="single",
    label_visibility="collapsed",
    key="active_view",
)
if active_view is None:
    active_view = "search"

if active_view == "search":
    selected_sample = st.pills(
        label=t(selected_lang, "quick_prompts_label"),
        options=SAMPLE_PROMPTS[selected_lang],
        selection_mode="single",
        key=f"quick_prompt_{selected_lang}",
    )

    typed_query = st.chat_input(t(selected_lang, "chat_placeholder"))

    active_query = typed_query or selected_sample
    if active_query and (
        typed_query is not None or st.session_state.get("last_sample_run") != selected_sample
    ):
        if typed_query is None:
            st.session_state["last_sample_run"] = selected_sample
        st.session_state["last_outcome"] = submit_query(
            active_query,
            selected_lang,
            api_url=api_url,
            session_token=session_token,
        )

    outcome: QueryOutcome | None = st.session_state.get("last_outcome")

    if outcome is None:
        st.info(t(selected_lang, "no_query_hint"))
    else:
        answer_col, citations_col = st.columns([3, 2], gap="large")
        with answer_col:
            render_answer_panel(outcome, selected_lang)
        with citations_col:
            render_citations_panel(outcome.citations, selected_lang)
            if outcome.citations:
                st.divider()
                st.subheader(t(selected_lang, "inspect_heading"))
                cited_ids = list(dict.fromkeys(c.document_id for c in outcome.citations))
                with st.form("inspect_source_form"):
                    chosen_doc_id = st.selectbox(
                        t(selected_lang, "inspect_select_label"),
                        options=cited_ids,
                        key="inspect_doc_id",
                    )
                    inspect_clicked = st.form_submit_button(t(selected_lang, "inspect_submit"))
                if inspect_clicked:
                    st.session_state["last_inspected_doc"] = open_authorized_document(
                        chosen_doc_id,
                        selected_lang,
                        api_url=api_url,
                        session_token=session_token,
                    )

        inspected: DocumentInspectOutcome | None = st.session_state.get("last_inspected_doc")
        if inspected is not None:
            if inspected.error_message:
                st.error(inspected.error_message)
            elif inspected.document is not None:
                render_source_document_card(inspected.document, selected_lang)

elif active_view == "filing":
    live_outcome: QueryOutcome | None = st.session_state.get("last_outcome")
    if live_outcome is not None and live_outcome.filing_suggestion is not None:
        active_suggestion = live_outcome.filing_suggestion
        default_doc_id = (
            live_outcome.citations[0].document_id if live_outcome.citations else "DOC-008"
        )
        is_live_filing = live_outcome.mode == "live"
    else:
        default_doc_id, active_suggestion = load_filing_contract_example()
        is_live_filing = False

    render_filing_suggestion_card(active_suggestion, selected_lang, is_live=is_live_filing)
    render_hitl_review_form(
        default_document_id=default_doc_id,
        suggestion=active_suggestion,
        lang=selected_lang,
        api_url=api_url,
        session_token=session_token,
    )

elif active_view == "audit":
    st.subheader(t(selected_lang, "audit_heading"))
    with st.form("refresh_audit_form"):
        fetch_clicked = st.form_submit_button(t(selected_lang, "audit_fetch_submit"))
    if fetch_clicked:
        st.session_state["server_audit_outcome"] = fetch_audit_log(
            selected_lang,
            api_url=api_url,
            session_token=session_token,
        )

    server_audit: AuditListOutcome | None = st.session_state.get("server_audit_outcome")
    local_history: list[AuditRecordView] = list(st.session_state.get("local_audit_history", []))

    if server_audit is not None and server_audit.error_message:
        st.error(server_audit.error_message)

    display_records: list[AuditRecordView] = (
        server_audit.records if server_audit is not None and server_audit.records else local_history
    )
    if not display_records:
        st.info(t(selected_lang, "audit_empty"))
    else:
        for audit_entry in display_records:
            render_audit_record_card(audit_entry, selected_lang)

render_footer(selected_lang)
