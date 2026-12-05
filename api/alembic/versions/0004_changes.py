"""Zmiany i bramki (M8): AI-BOM, istotność zmiany, bramki G0–G3, zgody SOD-12.

Revision ID: 0004
"""
from alembic import op

from app.models import AIBomVersion, ChangeApproval, ChangeGate, SystemChange

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

TENANT_EXPR = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"
TABLES = {
    "ai_bom_version": "SELECT, INSERT",
    "system_change": "SELECT, INSERT, UPDATE",
    "change_gate": "SELECT, INSERT, UPDATE",
    "change_approval": "SELECT, INSERT",
}


def upgrade() -> None:
    bind = op.get_bind()
    for model in (AIBomVersion, SystemChange, ChangeGate, ChangeApproval):
        model.__table__.create(bind, checkfirst=True)
    for table, grants in TABLES.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            f"USING (tenant_id = {TENANT_EXPR}) WITH CHECK (tenant_id = {TENANT_EXPR})"
        )
        op.execute(f"GRANT {grants} ON {table} TO vaglio_app")
    for table in ("ai_bom_version", "change_approval"):
        op.execute(
            f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            f"FOR EACH ROW EXECUTE FUNCTION forbid_change()"
        )


def downgrade() -> None:
    for table in ("change_approval", "change_gate", "system_change", "ai_bom_version"):
        op.execute(f"DROP TABLE IF EXISTS {table}")
