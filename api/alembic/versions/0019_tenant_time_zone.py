"""Strefa czasowa organizacji (tenant.time_zone).

„Dzisiaj” w API i CURRENT_DATE w bazie liczone były w UTC, więc terminy przesuwały się o dzień między północą
a 1:00 lub 2:00 czasu polskiego. Sesja dzierżawcy ustawia teraz TimeZone z tej kolumny (app/db.py). Istniejące
organizacje dostają Europe/Warsaw; nowe wybierają strefę przy onboardingu.

Revision ID: 0019
"""
from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # IF NOT EXISTS: na świeżej bazie 0001 tworzy tabele z bieżących modeli (create_all), więc kolumna już jest
    op.execute("ALTER TABLE tenant ADD COLUMN IF NOT EXISTS time_zone varchar(64) NOT NULL DEFAULT 'Europe/Warsaw'")
    # Administrator wybiera strefę przy onboardingu (app/routers/onboarding.py), tak jak nazwę i sektor
    op.execute("GRANT UPDATE (time_zone) ON tenant TO vaglio_app")


def downgrade() -> None:
    op.execute("REVOKE UPDATE (time_zone) ON tenant FROM vaglio_app")
    op.execute("ALTER TABLE tenant DROP COLUMN IF EXISTS time_zone")
