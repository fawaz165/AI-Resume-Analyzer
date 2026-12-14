# Production container for ResumeAI FastAPI backend (512 MB+ free-tier & Cloud Run compatible)
FROM python:3.11.9-slim

ARG SEMANTIC_ONNX_VARIANT=fp32

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    ONNX_MODEL_DIR=/app/.onnx-cache/all-MiniLM-L6-v2 \
    SEMANTIC_ONNX_VARIANT=${SEMANTIC_ONNX_VARIANT} \
    PORT=8080 \
    RESUMEAI_ENV=production \
    HISTORY_ENABLED=true

WORKDIR /app

# Create non-root runtime user
RUN addgroup --system appgroup && adduser --system --ingroup appgroup appuser

# Install locked runtime dependencies (FastAPI, PyMuPDF, ONNX Runtime, tokenizers, psycopg[binary])
COPY backend/requirements-lock.txt ./
RUN pip install --upgrade pip && \
    pip install -r requirements-lock.txt

# Copy FastAPI backend source
COPY backend/app ./app

# Pre-cache MiniLM ONNX weights + tokenizer.json during image build so cold starts never download from Hugging Face
RUN python -c "from app.services.job_matcher import ensure_onnx_model_files; ensure_onnx_model_files()"

RUN chown -R appuser:appgroup /app
USER appuser

EXPOSE 8080

# Single worker keeps MiniLM/ONNX memory well under 512 MB and keeps per-instance rate limits consistent.
# Uses the platform-injected $PORT (default 8080) and trusts reverse-proxy headers.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --workers 1 --proxy-headers --forwarded-allow-ips='*' --timeout-graceful-shutdown 30"]
