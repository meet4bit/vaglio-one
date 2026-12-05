"""Dawniej: prośby o kontakt z formularza strony (tabela contact_request).

Formularze strony nie należą do aplikacji (tabele usuwa migracja 0018), więc migracja zostaje pusta,
żeby ciąg wersji Alembic się nie zmienił.

Revision ID: 0011
"""

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
