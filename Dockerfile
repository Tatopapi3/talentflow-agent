FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements-docker.txt .
RUN pip install -r requirements-docker.txt

COPY . .

# Run as an unprivileged user.
RUN useradd --create-home appuser && chown -R appuser /app
USER appuser

# Public-demo defaults. Override with --set-env-vars on deploy.
ENV DEMO_MODE=1

# ONE worker with threads, not several workers: the demo's daily limits are
# counted in process memory, so more than one process would each keep their
# own count. Cloud Run is deployed with --max-instances=1 for the same reason.
CMD exec gunicorn --bind :${PORT:-8080} --workers 1 --threads 8 --timeout 120 server:app
