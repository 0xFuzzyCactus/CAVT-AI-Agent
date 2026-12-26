"""A small development console to verify UI → API → database connectivity."""

import os

import httpx
import streamlit as st

API = os.environ.get("CAVT_API_URL", "http://127.0.0.1:8000")


def check_services() -> dict[str, bool]:
    try:
        response = httpx.get(f"{API}/ready", timeout=5, trust_env=False)
        if response.status_code in (200, 503):
            data = response.json()
            if isinstance(data, dict):
                return {key: data.get(key) is True for key in ("pgvector", "ocr_data")}
    except (httpx.HTTPError, ValueError):
        pass
    return {}


st.set_page_config(page_title="CAVT · Development", page_icon="📂")
st.caption("CAVT  /  SCHOOL 42                                 •  DEVELOPMENT")
st.title("AI Documentation Officer")
st.write("بيئة التطوير · فحص الاتصال بالخدمات")
st.button("Refresh status  ·  تحديث الحالة", icon=":material/refresh:")
checks = check_services()
for label, available in [
    ("FastAPI", bool(checks)),
    ("PostgreSQL + pgvector", checks.get("pgvector")),
    ("Tesseract  ·  العربية والإنجليزية", checks.get("ocr_data")),
]:
    with st.container(border=True, horizontal=True, vertical_alignment="center"):
        st.write(label)
        if available:
            st.badge("Ready  ·  جاهز", color="green", icon=":material/check_circle:")
        else:
            st.badge("Unavailable  ·  غير متاح", color="red", icon=":material/error:")

st.caption("Local development only. Search, model inference and real documents are disabled.")
