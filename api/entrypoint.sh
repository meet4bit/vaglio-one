#!/bin/sh
# Tryby jednego obrazu:
#   migrate  osobne zadanie przed wdrożeniem: migracje i kotwice końców łańcuchów.
#            Jako jedyne dostaje poświadczenia właściciela tabel (DATABASE_URL_OWNER).
#   serve    (domyślnie) serwer API z rolą aplikacji. Poświadczeń właściciela nie dostaje wcale:
#            właściciel omija RLS i może wyłączyć triggery dziennika, więc nie ma go w procesie obsługującym żądania.
#   platform  API panelu zespołu VAGLIO z rolą vaglio_platform, za Cloudflare Access.
#   reminders jednorazowo: przypomnienia o licencjach (cron na hoście, codziennie rano).
set -e

if [ "$1" = "migrate" ]; then
  echo "[vaglio] migracje bazy danych"
  alembic upgrade head
  echo "[vaglio] kotwice łańcuchów audytu i dowodów"
  python -m app.anchor
  python -m app.dbroles
  exit 0
fi

if [ -n "${DATABASE_URL_OWNER}" ]; then
  echo "[vaglio] BŁĄD: tryb $1 nie może dostać DATABASE_URL_OWNER (tylko zadanie migracji)"
  exit 1
fi

if [ "$1" = "reminders" ]; then
  exec python -m app.reminders
fi

if [ "$1" = "platform" ]; then
  echo "[vaglio] start API panelu"
  exec uvicorn app.platform_api:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-127.0.0.1}"
fi

if [ -n "${DATABASE_URL_OWNER}" ]; then
  echo "[vaglio] BŁĄD: serwer API nie może dostać DATABASE_URL_OWNER. Migracje uruchamia osobne zadanie: entrypoint.sh migrate"
  exit 1
fi

# Adres klienta: nagłówki X-Forwarded-* przyjmujemy tylko od zaufanego proxy (nginx).
set -- uvicorn app.main:app --host 0.0.0.0 --port 8000 \
  --proxy-headers --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-127.0.0.1}"
if [ "${APP_ENV}" = "local" ]; then
  set -- "$@" --reload --reload-dir /srv/app/app
fi
echo "[vaglio] start API (${APP_ENV:-prod})"
exec "$@"
