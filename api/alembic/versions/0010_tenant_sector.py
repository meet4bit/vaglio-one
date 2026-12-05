"""Sektor dzierżawcy: bank | financial | other.

Od sektora zależą przepisy sektorowe (app/sector.py): DORA tylko w sektorze finansowym, Rekomendacja W
tylko w bankach. Istniejący dzierżawcy dostają „bank”, czyli zachowanie sprzed zmiany.

Revision ID: 0010
"""
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Świeża baza ma kolumnę już z modeli (0001 tworzy tabele z metadanych), stąd IF NOT EXISTS
    op.execute("ALTER TABLE tenant ADD COLUMN IF NOT EXISTS sector varchar(20) NOT NULL DEFAULT 'bank'")
    op.execute("""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_tenant_sector') THEN
                ALTER TABLE tenant ADD CONSTRAINT ck_tenant_sector CHECK (sector IN ('bank', 'financial', 'other'));
            END IF;
        END $$;
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE tenant DROP CONSTRAINT IF EXISTS ck_tenant_sector")
    op.execute("ALTER TABLE tenant DROP COLUMN IF EXISTS sector")
