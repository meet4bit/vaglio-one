"""Monitoring i incydenty (M8/M9): kontrole po wdrożeniu, incydenty z równoległą klasyfikacją.

Revision ID: 0003
"""
from alembic import op

from app.models import Incident, IncidentClassification, Monitor, MonitorSample

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

TENANT_EXPR = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"
TABLES = {
    "monitor": "SELECT, INSERT, UPDATE",
    "monitor_sample": "SELECT, INSERT",
    "incident": "SELECT, INSERT, UPDATE",
    "incident_classification": "SELECT, INSERT, UPDATE",
}


def upgrade() -> None:
    bind = op.get_bind()
    for model in (Monitor, MonitorSample, Incident, IncidentClassification):
        model.__table__.create(bind, checkfirst=True)
    for table, grants in TABLES.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            f"USING (tenant_id = {TENANT_EXPR}) WITH CHECK (tenant_id = {TENANT_EXPR})"
        )
        op.execute(f"GRANT {grants} ON {table} TO vaglio_app")
    op.execute(
        "CREATE TRIGGER monitor_sample_append_only BEFORE UPDATE OR DELETE ON monitor_sample "
        "FOR EACH ROW EXECUTE FUNCTION forbid_change()"
    )


def downgrade() -> None:
    for table in ("incident_classification", "incident", "monitor_sample", "monitor"):
        op.execute(f"DROP TABLE IF EXISTS {table}")
