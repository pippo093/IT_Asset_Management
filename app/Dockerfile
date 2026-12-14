# syntax=docker/dockerfile:1
# Piattaforma IT: immagine dell'app (demo sul PC; la stessa base servirà per Azure).
FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /bin/uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    PIATTAFORMA_DATI=/dati

WORKDIR /app
# Prima le dipendenze (strato riutilizzato se cambia solo il codice), poi l'app.
# Se la rete aziendale ispeziona l'HTTPS, il certificato si passa come segreto:
#   docker build --secret id=ca_aziendale,src=certificati.pem -t piattaforma-it:demo .
COPY pyproject.toml uv.lock ./
RUN --mount=type=secret,id=ca_aziendale \
    if [ -s /run/secrets/ca_aziendale ]; then export SSL_CERT_FILE=/run/secrets/ca_aziendale; fi; \
    uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN --mount=type=secret,id=ca_aziendale \
    if [ -s /run/secrets/ca_aziendale ]; then export SSL_CERT_FILE=/run/secrets/ca_aziendale; fi; \
    uv sync --frozen --no-dev --no-editable

# Utente senza privilegi; i dati (database SQLite) stanno nel volume /dati.
RUN useradd --system --uid 10001 --no-create-home app && mkdir -p /dati && chown app /dati
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/salute')"
CMD ["uvicorn", "--factory", "piattaforma_it.main:create_app", "--host", "0.0.0.0", "--port", "8000"]
