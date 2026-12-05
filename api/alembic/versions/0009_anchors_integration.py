"""Źródło wyników monitoringu i klucze integracji (S6 z raportu).

- monitor_sample: kolumny source, recorded_by, integration_key_id; dotychczasowe wyniki dostają
  source='manual' bez recorded_by i interfejs pokazuje je jako „bez oznaczenia źródła”,
- integration_key: konto serwisowe narzędzia monitoringu z RLS dzierżawcy.

Kotwice łańcuchów (S3) nie potrzebują tabeli: leżą poza bazą (app/anchor.py).

Revision ID: 0009
"""
from alembic import op

from app.models import IntegrationKey

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

TENANT_EXPR = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"


def upgrade() -> None:
    # Świeża baza ma tabelę i kolumny już z modeli (0001 tworzy schemat z metadanych), stąd IF NOT EXISTS
    IntegrationKey.__table__.create(op.get_bind(), checkfirst=True)
    op.execute("ALTER TABLE integration_key ENABLE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON integration_key")
    op.execute(f"CREATE POLICY tenant_isolation ON integration_key "
               f"USING (tenant_id = {TENANT_EXPR}) WITH CHECK (tenant_id = {TENANT_EXPR})")
    op.execute("GRANT SELECT, INSERT, UPDATE ON integration_key TO vaglio_app")

    # ADD COLUMN z wartością domyślną nie wywołuje UPDATE, więc trigger tylko do dopisywania nie protestuje
    op.execute("ALTER TABLE monitor_sample ADD COLUMN IF NOT EXISTS source varchar(12) NOT NULL DEFAULT 'manual'")
    op.execute("ALTER TABLE monitor_sample ALTER COLUMN source SET DEFAULT 'manual'")
    op.execute("ALTER TABLE monitor_sample ADD COLUMN IF NOT EXISTS recorded_by uuid REFERENCES principal(id)")
    op.execute("ALTER TABLE monitor_sample ADD COLUMN IF NOT EXISTS integration_key_id uuid REFERENCES integration_key(id)")


def downgrade() -> None:
    for col in ("integration_key_id", "recorded_by", "source"):
        op.execute(f"ALTER TABLE monitor_sample DROP COLUMN IF EXISTS {col}")
    op.execute("DROP TABLE IF EXISTS integration_key")
