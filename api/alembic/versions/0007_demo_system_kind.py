"""Dawniej: rodzaj systemu w zgłoszeniu z formularza strony (tabela demo_request).

Formularze strony nie należą do aplikacji (tabele usuwa migracja 0018), więc migracja zostaje pusta,
żeby ciąg wersji Alembic się nie zmienił.

Revision ID: 0007
"""
import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Bazy założone wcześniej mają tabelę: kolumna jak dawniej, do czasu migracji 0018
    if sa.inspect(op.get_bind()).has_table("demo_request"):
        cols = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("demo_request")}
        if "system_kind" not in cols:
            op.add_column("demo_request", sa.Column("system_kind", sa.String(20), nullable=True))


def downgrade() -> None:
    pass
