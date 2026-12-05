"""Wycofanie systemu (usunięcie logiczne).

Wcześniej migracja zakładała też tabelę zgłoszeń z formularza strony (demo_request); formularze strony nie należą
do aplikacji, a tabelę usuwa migracja 0018.

Revision ID: 0006
"""
import sqlalchemy as sa
from alembic import op


revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    cols = {c["name"] for c in sa.inspect(bind).get_columns("ai_system")}
    if "retired_reason" not in cols:
        op.add_column("ai_system", sa.Column("retired_reason", sa.Text(), nullable=True))
        op.add_column("ai_system", sa.Column("retired_by", sa.UUID(), sa.ForeignKey("principal.id"), nullable=True))
        op.add_column("ai_system", sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    for c in ("retired_at", "retired_by", "retired_reason"):
        op.drop_column("ai_system", c)
