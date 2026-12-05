"""Powiązania i wpływ: procesy banku i ich powiązania z systemami AI.

Revision ID: 0005
"""
from alembic import op

from app.models import BusinessProcess, ProcessLink

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

TENANT_EXPR = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"


def upgrade() -> None:
    bind = op.get_bind()
    BusinessProcess.__table__.create(bind, checkfirst=True)
    ProcessLink.__table__.create(bind, checkfirst=True)
    for table in ("business_process", "process_link"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            f"USING (tenant_id = {TENANT_EXPR}) WITH CHECK (tenant_id = {TENANT_EXPR})"
        )
    op.execute("GRANT SELECT, INSERT, UPDATE ON business_process TO vaglio_app")
    # Powiązanie można usunąć (to konfiguracja, nie dowód); zmiana trafia do dziennika audytu
    op.execute("GRANT SELECT, INSERT, DELETE ON process_link TO vaglio_app")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS process_link")
    op.execute("DROP TABLE IF EXISTS business_process")
