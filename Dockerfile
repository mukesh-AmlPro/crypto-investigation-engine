# AMLPro Trace production image
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    ENVIRONMENT=production \
    AMLPRO_CASES_DB_PATH=/var/lib/amlpro/amlpro_cases.sqlite3 \
    AMLPRO_EVIDENCE_DIR=/var/lib/amlpro/evidence_vault \
    AMLPRO_AUDIT_CHECKPOINT_DIR=/var/lib/amlpro/audit-checkpoints

WORKDIR /app
# requirements.lock pins every runtime package so each build installs the versions CI tested.
COPY backend/requirements.txt backend/requirements.lock backend/
RUN pip install --upgrade pip && pip install -r backend/requirements.txt -c backend/requirements.lock

COPY backend backend
COPY frontend frontend

# Fix mounted-volume ownership at startup, then drop privileges to the amlpro user.
RUN apt-get update && apt-get install -y --no-install-recommends gosu \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --home /var/lib/amlpro amlpro \
    && mkdir -p /var/lib/amlpro/evidence_vault /var/lib/amlpro/audit-checkpoints \
    && chown -R amlpro:amlpro /var/lib/amlpro
USER root
WORKDIR /app/backend
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import os,urllib.request,sys; url='http://127.0.0.1:'+os.getenv('PORT','8000')+'/ready'; sys.exit(0 if urllib.request.urlopen(url, timeout=4).status==200 else 1)"

# --proxy-headers + FORWARDED_ALLOW_IPS make request.client the real client IP
# behind your load balancer, which login throttling and audit records rely on.
# A single worker is required: SQLite + in-process rate limiting.
CMD ["sh", "-c", "chown -R amlpro:amlpro /var/lib/amlpro && exec gosu amlpro uvicorn app.main:app --host 0.0.0.0 --port \"${PORT:-8000}\" --workers 1 --proxy-headers --forwarded-allow-ips=\"${FORWARDED_ALLOW_IPS:-127.0.0.1}\""]
