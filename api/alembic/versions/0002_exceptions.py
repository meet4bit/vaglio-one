"""Wyjątki i akceptacje: odstępstwa z dwiema decyzjami (SOD-06).

Revision ID: 0002
"""
from alembic import op

from app.models import ExceptionDecision, PolicyException

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

TENANT_EXPR = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"


def upgrade() -> None:
    bind = op.get_bind()
    PolicyException.__table__.create(bind, checkfirst=True)
    ExceptionDecision.__table__.create(bind, checkfirst=True)
    for table in ("policy_exception", "exception_decision"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            f"USING (tenant_id = {TENANT_EXPR}) WITH CHECK (tenant_id = {TENANT_EXPR})"
        )
    op.execute("GRANT SELECT, INSERT, UPDATE ON policy_exception TO vaglio_app")
    op.execute("GRANT SELECT, INSERT ON exception_decision TO vaglio_app")
    op.execute(
        "CREATE TRIGGER exception_decision_append_only BEFORE UPDATE OR DELETE ON exception_decision "
        "FOR EACH ROW EXECUTE FUNCTION forbid_change()"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS exception_decision")
    op.execute("DROP TABLE IF EXISTS policy_exception")
