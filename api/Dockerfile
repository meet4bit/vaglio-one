# Obraz API (etap prod). Lokalnie docker-compose.yml ustawia APP_ENV=local, a entrypoint.sh włącza wtedy
# przeładowanie kodu (--reload). Testy i dane demonstracyjne są w repozytorium meet4bit/vaglio-demo.
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

# /var/lib/vaglio/anchors: lokalny magazyn kotwic łańcuchów (wolumen); w produkcji kotwice idą do S3
RUN pip install --no-cache-dir uv==0.12.1 \
 && useradd --create-home --uid 10001 app \
 && mkdir -p /var/lib/vaglio/anchors && chown -R app:app /var/lib/vaglio

WORKDIR /srv/app
COPY pyproject.toml uv.lock ./

FROM base AS prod
RUN uv sync --frozen --no-install-project --no-dev
COPY alembic.ini entrypoint.sh ./
COPY alembic ./alembic
COPY app ./app
RUN chmod +x entrypoint.sh && chown -R app:app /srv/app
ENV APP_ENV=prod
USER app
EXPOSE 8000
ENTRYPOINT ["./entrypoint.sh"]
