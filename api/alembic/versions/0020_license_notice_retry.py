"""Ponowna wysyłka przypomnienia o licencji po nieudanej wysyłce.

Wpis w license_notice powstaje przed wysyłką (unikalność chroni przed podwójną wiadomością). Gdy żaden
administrator nie dostał wiadomości, app/reminders.py usuwa wpis, żeby następne uruchomienie spróbowało ponownie,
a przy częściowej wysyłce zapisuje liczbę doręczonych.

Revision ID: 0020
"""
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("GRANT DELETE, UPDATE (recipients) ON license_notice TO vaglio_platform")


def downgrade() -> None:
    op.execute("REVOKE DELETE, UPDATE (recipients) ON license_notice FROM vaglio_platform")
