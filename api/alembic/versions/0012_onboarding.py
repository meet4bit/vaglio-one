"""Uruchomienie organizacji po zaproszeniu: data potwierdzenia danych przez administratora.

Rola aplikacji może zmienić tylko nazwę, sektor i datę uruchomienia własnej organizacji (RLS tenant_self).

Revision ID: 0012
Revises: 0011
"""
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE tenant ADD COLUMN IF NOT EXISTS onboarded_at timestamptz")
    # Organizacje sprzed tej migracji (dane demo i testowe) traktujemy jako uruchomione
    op.execute("UPDATE tenant SET onboarded_at = created_at WHERE onboarded_at IS NULL")
    op.execute("GRANT UPDATE (name, sector, onboarded_at) ON tenant TO vaglio_app")


def downgrade() -> None:
    op.execute("REVOKE UPDATE (name, sector, onboarded_at) ON tenant FROM vaglio_app")
    op.drop_column("tenant", "onboarded_at")
