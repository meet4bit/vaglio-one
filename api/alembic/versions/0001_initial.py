"""Schemat początkowy: tabele, Row-Level Security, tabele tylko do dopisywania, uprawnienia roli aplikacji.

Revision ID: 0001
"""
from alembic import op

from app.models import Base

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TENANT_TABLES = [
    "principal",
    "vendor",
    "contract",
    "ai_system",
    "system_relation",
    "risk",
    "validation",
    "plan_metric",
    "run",
    "metric_result",
    "signature",
    "finding",
    "evidence_record",
    "audit_event",
]
APPEND_ONLY = ["evidence_record", "audit_event", "signature"]
TENANT_EXPR = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)

    # Dzierżawca widzi tylko siebie
    op.execute("ALTER TABLE tenant ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_self ON tenant USING (id = {TENANT_EXPR})")
    op.execute("GRANT SELECT ON tenant TO vaglio_app")

    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            f"USING (tenant_id = {TENANT_EXPR}) WITH CHECK (tenant_id = {TENANT_EXPR})"
        )
        if table in APPEND_ONLY:
            op.execute(f"GRANT SELECT, INSERT ON {table} TO vaglio_app")
        else:
            op.execute(f"GRANT SELECT, INSERT, UPDATE ON {table} TO vaglio_app")

    # Usuwanie wierszy nie występuje w aplikacji (brak twardego usuwania). Wyjątek: wyniki
    # i metryki planu w wersji roboczej, które można poprawiać przed podpisem.
    op.execute("GRANT DELETE ON plan_metric, metric_result TO vaglio_app")
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO vaglio_app")

    # Tabele tylko do dopisywania: wyzwalacz blokuje UPDATE i DELETE także dla właściciela
    op.execute(
        """
        CREATE OR REPLACE FUNCTION forbid_change() RETURNS trigger AS $$
        BEGIN
          RAISE EXCEPTION 'Tabela % jest tylko do dopisywania', TG_TABLE_NAME;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    for table in APPEND_ONLY:
        op.execute(
            f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            f"FOR EACH ROW EXECUTE FUNCTION forbid_change()"
        )


def downgrade() -> None:
    for table in APPEND_ONLY:
        op.execute(f"DROP TRIGGER IF EXISTS {table}_append_only ON {table}")
    op.execute("DROP FUNCTION IF EXISTS forbid_change()")
    Base.metadata.drop_all(bind=op.get_bind())
