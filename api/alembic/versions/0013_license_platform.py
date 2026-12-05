"""Licencje organizacji, przypomnienia i rola panelu zespołu VAGLIO.

Rola vaglio_platform (bez BYPASSRLS) widzi wszystkie organizacje, ale tylko tabele potrzebne do zarządzania:
tenant, principal, license, license_notice, platform_audit. Treści klientów (systemy, ryzyka, walidacje,
dowody, dziennik audytu) są dla niej niedostępne: brak uprawnień do tych tabel. Ostatnią aktywność
organizacji podaje funkcja platform_tenant_activity() (sama data, bez treści wpisów).
Hasło roli ustawia zadanie migracji z VAGLIO_PLATFORM_PASSWORD (app/dbroles.py).

Revision ID: 0013
"""
from alembic import op

from app.models import License, LicenseNotice, PlatformAudit

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

TENANT_EXPR = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"
PLATFORM_TABLES = ("tenant", "principal", "license", "license_notice", "platform_audit")


def _policy(table: str, name: str, sql: str) -> None:
    op.execute(f"""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = '{table}' AND policyname = '{name}') THEN
                {sql};
            END IF;
        END $$;
    """)


def upgrade() -> None:
    bind = op.get_bind()
    for model in (License, LicenseNotice, PlatformAudit):
        model.__table__.create(bind, checkfirst=True)

    op.execute("""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vaglio_platform') THEN
                CREATE ROLE vaglio_platform NOLOGIN NOBYPASSRLS NOSUPERUSER NOCREATEDB NOCREATEROLE;
            END IF;
        END $$;
    """)
    op.execute("DO $$ BEGIN EXECUTE format('GRANT CONNECT ON DATABASE %I TO vaglio_platform', current_database()); END $$")
    op.execute("GRANT USAGE ON SCHEMA public TO vaglio_platform")

    # Licencja: aplikacja czyta tylko licencję własnej organizacji
    for table in ("license", "platform_audit"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    _policy("license", "tenant_isolation",
            f"CREATE POLICY tenant_isolation ON license USING (tenant_id = {TENANT_EXPR}) WITH CHECK (tenant_id = {TENANT_EXPR})")
    op.execute("GRANT SELECT ON license TO vaglio_app")
    # Przypomnienia mają RLS przez licencję; aplikacja ich nie czyta
    op.execute("ALTER TABLE license_notice ENABLE ROW LEVEL SECURITY")

    # Panel: pełny widok tabel zarządczych dla roli platformy (polityki tylko dla tej roli)
    for table in PLATFORM_TABLES:
        _policy(table, "platform_all", f"CREATE POLICY platform_all ON {table} TO vaglio_platform USING (true) WITH CHECK (true)")
    # Zmiany tylko w kolumnach, których panel potrzebuje: bez idp_subject, tenant_id, e-maila (przejęcie konta)
    op.execute("REVOKE UPDATE ON tenant, principal, license FROM vaglio_platform")
    op.execute("GRANT SELECT, INSERT ON tenant, principal, license TO vaglio_platform")
    op.execute("GRANT UPDATE (name, sector) ON tenant TO vaglio_platform")
    op.execute("GRANT UPDATE (role, line, capabilities) ON principal TO vaglio_platform")
    op.execute("GRANT SELECT, INSERT ON license_notice, platform_audit TO vaglio_platform")
    op.execute("GRANT USAGE, SELECT ON SEQUENCE license_notice_id_seq, platform_audit_id_seq TO vaglio_platform")

    # Dziennik panelu tylko do dopisywania (forbid_change z migracji 0001)
    op.execute("DROP TRIGGER IF EXISTS platform_audit_append_only ON platform_audit")
    op.execute("CREATE TRIGGER platform_audit_append_only BEFORE UPDATE OR DELETE ON platform_audit "
               "FOR EACH ROW EXECUTE FUNCTION forbid_change()")

    # Ostatnia aktywność organizacji bez dostępu do treści dziennika
    op.execute("""
        CREATE OR REPLACE FUNCTION platform_tenant_activity()
        RETURNS TABLE (tenant_id uuid, last_at timestamptz)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
            SELECT tenant_id, max(at) FROM public.audit_event GROUP BY tenant_id
        $$;
    """)
    op.execute("REVOKE ALL ON FUNCTION platform_tenant_activity() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION platform_tenant_activity() TO vaglio_platform")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS platform_tenant_activity()")
    for table in PLATFORM_TABLES:
        op.execute(f"DROP POLICY IF EXISTS platform_all ON {table}")
    op.execute("DROP TABLE IF EXISTS license_notice")
    op.execute("DROP TABLE IF EXISTS platform_audit")
    op.execute("DROP TABLE IF EXISTS license")
