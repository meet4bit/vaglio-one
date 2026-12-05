"""Usunięcie tabel formularzy strony (contact_request, demo_request) z bazy aplikacji.

Formularze strony produktu nie są częścią aplikacji. Instalacje, które je miały (dawne migracje 0006, 0007 i 0011),
tracą tabele. Kto chce zachować zgłoszenia, zmienia nazwy tabel albo robi kopię przed tą migracją.

Revision ID: 0018
"""
from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DROP TABLE IF EXISTS contact_request")
    op.execute("DROP TABLE IF EXISTS demo_request")


def downgrade() -> None:
    pass
