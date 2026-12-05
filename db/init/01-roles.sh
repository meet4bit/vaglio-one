#!/bin/sh
# Tworzy rolę aplikacji bez BYPASSRLS. Tabele należą do vaglio_owner (migracje),
# a aplikacja łączy się jako vaglio_app, więc Row-Level Security zawsze obowiązuje.
# Hasło i nazwa bazy idą jako zmienne psql (:'pw', :"db"): apostrof w haśle nie zmienia polecenia SQL.
set -e
psql -v ON_ERROR_STOP=1 -v pw="$VAGLIO_APP_PASSWORD" -v db="$POSTGRES_DB" \
  --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-'EOSQL'
  DO $$
  BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vaglio_app') THEN
      CREATE ROLE vaglio_app LOGIN NOBYPASSRLS NOSUPERUSER NOCREATEDB NOCREATEROLE;
    END IF;
  END
  $$;
  ALTER ROLE vaglio_app PASSWORD :'pw';
  GRANT CONNECT ON DATABASE :"db" TO vaglio_app;
  GRANT USAGE ON SCHEMA public TO vaglio_app;
EOSQL
