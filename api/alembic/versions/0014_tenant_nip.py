"""NIP organizacji klienta (panel zespołu).

Kolumna opcjonalna: 10 cyfr bez separatorów (format i sumę kontrolną sprawdza app/platform_api.py).
Rola panelu vaglio_platform dostaje UPDATE tylko tej kolumny, obok nazwy i sektora (migracja 0013).

Revision ID: 0014
"""
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE tenant ADD COLUMN IF NOT EXISTS nip varchar(10)")
    op.execute("""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_tenant_nip') THEN
                ALTER TABLE tenant ADD CONSTRAINT ck_tenant_nip CHECK (nip ~ '^[0-9]{10}$');
            END IF;
        END $$;
    """)
    op.execute("GRANT UPDATE (nip) ON tenant TO vaglio_platform")


def downgrade() -> None:
    op.execute("REVOKE UPDATE (nip) ON tenant FROM vaglio_platform")
    op.execute("ALTER TABLE tenant DROP CONSTRAINT IF EXISTS ck_tenant_nip")
    op.execute("ALTER TABLE tenant DROP COLUMN IF EXISTS nip")
