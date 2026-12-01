# Image de serving : code uniquement. Le modèle (bundle exporté du registre, `make export-model`) est monté
# en lecture seule dans /app/serving_model : changer de version ou faire un rollback ne demande pas de rebuild.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    MODEL_DIR=/app/serving_model FEEDBACK_DB=/app/runtime/feedback.db

WORKDIR /app
COPY requirements-serving.txt .
RUN pip install -r requirements-serving.txt

COPY params.yaml ./
COPY src/ src/
COPY mlops/__init__.py mlops/
COPY mlops/drift/ mlops/drift/
COPY serving/ serving/

RUN useradd --uid 10001 --create-home app && mkdir -p /app/runtime /app/serving_model && chown -R app /app/runtime
USER app

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(urllib.request.urlopen('http://127.0.0.1:8000/health').status != 200)"

CMD ["uvicorn", "serving.app:app", "--host", "0.0.0.0", "--port", "8000"]
