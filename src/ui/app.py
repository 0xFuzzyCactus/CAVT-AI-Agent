"""Bilingual Arabic (RTL) / English (LTR) Streamlit query interface for CAVT.

Calls FastAPI over HTTP exclusively (zero raw database/index access from the UI)
and never sends client-supplied roles in query payloads.
"""

from __future__ import annotations

import streamlit as st

from src.ui.api_client import QueryOutcome, api_base_url, check_services, submit_query
from src.ui.components import (
    render_answer_panel,
    render_citations_panel,
    render_footer,
    render_hero,
    render_service_status,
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
if "last_outcome" not in st.session_state:
    st.session_state["last_outcome"] = None

with st.sidebar:
    selected_lang: UiLanguage = st.radio(
        label=t(st.session_state["ui_lang"], "lang_label"),
        options=("ar", "en"),
        format_func=lambda code: LANGUAGE_OPTIONS[code],
        horizontal=True,
        key="ui_lang",
    )
    st.divider()
    st.button(t(selected_lang, "refresh_button"), icon=":material/refresh:")
    service_checks = check_services(api_base_url())
    render_service_status(service_checks, selected_lang)

st.markdown(build_theme_css(selected_lang), unsafe_allow_html=True)
render_hero(selected_lang)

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
        api_url=api_base_url(),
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

render_footer(selected_lang)
