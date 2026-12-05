#!/bin/sh
# Tworzy rolę aplikacji bez BYPASSRLS. Tabele należą do vaglio_owner (migracje),
# a aplikacja łączy się jako vaglio_app, więc Row-Level Security zawsze obowiązuje.
set -e
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
  DO \$\$
  BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vaglio_app') THEN
      CREATE ROLE vaglio_app LOGIN PASSWORD '${VAGLIO_APP_PASSWORD}' NOBYPASSRLS NOSUPERUSER NOCREATEDB NOCREATEROLE;
    END IF;
  END
  \$\$;
  GRANT CONNECT ON DATABASE ${POSTGRES_DB} TO vaglio_app;
  GRANT USAGE ON SCHEMA public TO vaglio_app;
EOSQL
