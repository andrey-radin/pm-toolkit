FROM node:22-bookworm-slim@sha256:bb1bfa8eeb0ecbb463fc52f1b689d147b73f53cc57ab6cf0d22eb27504e27070 AS frontend
WORKDIR /build
COPY prototype/package.json prototype/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY prototype/build.mjs prototype/index.html prototype/tsconfig.json ./
COPY prototype/src ./src
RUN npm run build

FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS pilot
RUN apt-get update && apt-get install -y --no-install-recommends libreoffice-writer python3-uno fonts-liberation \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir playwright==1.56.0 openpyxl==3.1.5 python-docx==1.2.0 pypdf==6.4.0 \
    && playwright install --with-deps --only-shell chromium
WORKDIR /check
COPY scripts/b6/ ./
ENTRYPOINT ["python", "pilot.py"]

FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS workspace
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr-rus tesseract-ocr-eng libreoffice-writer python3-uno fonts-liberation \
    && rm -rf /var/lib/apt/lists/*
ENV TESSDATA_PREFIX=/usr/share/tesseract-ocr/5/tessdata
ENV PM_TOOLKIT_LO_PYTHON=/usr/bin/python3 PM_TOOLKIT_SOFFICE=/usr/bin/soffice
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PM_TOOLKIT_DATA_DIR=/data
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --system --uid 10001 --create-home appuser \
    && mkdir -p /data/files && chown -R appuser /data
COPY src/pm_toolkit/ ./src/pm_toolkit/
COPY --from=frontend /build/dist ./prototype/dist
USER appuser
EXPOSE 8000
HEALTHCHECK --interval=5s --timeout=3s --start-period=5s --retries=6 CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/api/health', timeout=2); u.urlopen('http://127.0.0.1:8000/', timeout=2)"
CMD ["python", "-m", "uvicorn", "pm_toolkit.app:app", "--app-dir", "src", "--host", "0.0.0.0", "--port", "8000"]
