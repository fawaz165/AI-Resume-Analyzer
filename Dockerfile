# Production container for ResumeAI FastAPI backend (Google Cloud Run compatible)
FROM python:3.11.9-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/app/.hf-cache \
    PORT=8080 \
    RESUMEAI_ENV=production \
    HISTORY_ENABLED=true

WORKDIR /app

# Create non-root runtime user
RUN addgroup --system appgroup && adduser --system --ingroup appgroup appuser

# Install CPU-only PyTorch first, then locked runtime dependencies (including psycopg[binary])
COPY backend/requirements-torch-cpu.txt backend/requirements-lock.txt ./
RUN pip install --upgrade pip && \
    pip install --index-url https://download.pytorch.org/whl/cpu -r requirements-torch-cpu.txt && \
    pip install -r requirements-lock.txt

# Pre-cache SentenceTransformer weights during image build so Cloud Run cold starts never download from Hugging Face
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2')"

# Copy FastAPI backend source
COPY backend/app ./app

RUN chown -R appuser:appgroup /app
USER appuser

EXPOSE 8080

# Single worker avoids duplicating PyTorch/MiniLM memory across processes and keeps rate limits consistent per instance.
# Uses Cloud Run's injected $PORT (default 8080) and trusts Cloud Run reverse-proxy headers.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --workers 1 --proxy-headers --forwarded-allow-ips='*' --timeout-graceful-shutdown 30"]
