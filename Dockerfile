FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false \
    TESSDATA_PREFIX=/app/.local/tessdata
WORKDIR /app
COPY requirements.txt .
RUN python -m pip install --no-cache-dir --only-binary=:all: -r requirements.txt
COPY scripts/setup_env.py scripts/
RUN python scripts/setup_env.py --ocr-only && useradd --create-home --uid 10001 cavt \
    && chown -R cavt:cavt /app/.local
COPY contracts/ contracts/
COPY data/fixtures/ data/fixtures/
COPY src/ src/
USER cavt
CMD ["python", "-m", "uvicorn", "src.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
