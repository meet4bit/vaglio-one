"""Akceptacja Regulaminu i Umowy powierzenia przez administratora organizacji (app/legal.py).

Tabela tylko do dopisywania, z RLS dzierżawcy. Rola aplikacji: SELECT i INSERT własnej organizacji.
Rola panelu vaglio_platform: tylko odczyt wszystkich wierszy (kolumna w liście organizacji); tabela nie zawiera
treści klienta. Panel nie zapisuje akceptacji: zespół nie może zaakceptować umowy za klienta.
Bez uzupełniania danych wstecz: organizacje uruchomione wcześniej zaakceptują dokumenty przy następnym logowaniu.

Revision ID: 0015
"""
from alembic import op

from app.models import LegalAcceptance

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

TENANT_EXPR = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"


def _policy(name: str, sql: str) -> None:
    op.execute(f"""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'legal_acceptance' AND policyname = '{name}') THEN
                {sql};
            END IF;
        END $$;
    """)


def upgrade() -> None:
    LegalAcceptance.__table__.create(op.get_bind(), checkfirst=True)
    op.execute("ALTER TABLE legal_acceptance ENABLE ROW LEVEL SECURITY")
    _policy("tenant_isolation", "CREATE POLICY tenant_isolation ON legal_acceptance "
            f"USING (tenant_id = {TENANT_EXPR}) WITH CHECK (tenant_id = {TENANT_EXPR})")
    _policy("platform_read", "CREATE POLICY platform_read ON legal_acceptance FOR SELECT TO vaglio_platform USING (true)")
    # Na świeżej bazie migracja 0001 (create_all) mogła już założyć tabelę; uprawnienia ustawiamy od nowa
    op.execute("REVOKE ALL ON legal_acceptance FROM vaglio_app, vaglio_platform")
    op.execute("GRANT SELECT, INSERT ON legal_acceptance TO vaglio_app")
    op.execute("GRANT SELECT ON legal_acceptance TO vaglio_platform")
    op.execute("DROP TRIGGER IF EXISTS legal_acceptance_append_only ON legal_acceptance")
    op.execute("CREATE TRIGGER legal_acceptance_append_only BEFORE UPDATE OR DELETE ON legal_acceptance "
               "FOR EACH ROW EXECUTE FUNCTION forbid_change()")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS legal_acceptance")
