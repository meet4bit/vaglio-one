"""Ochrona przed wyścigami (C8) i domknięcie zmian drobnych po wdrożeniu (C5).

- jedna otwarta walidacja na system (częściowy indeks unikalny),
- jeden wynik monitoringu na dzień,
- zmiany drobne, które utknęły jako „deployed”, przechodzą w „completed”
  (nie mają bramki G3, więc nic innego ich nie zamknie).

Revision ID: 0008
"""
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Świeża baza dostaje indeksy już z modeli (0001 tworzy tabele z metadanych), stąd IF NOT EXISTS
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_validation_open_per_system "
               "ON validation (system_id) WHERE status <> 'closed'")
    op.execute("""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_monitor_sample_day') THEN
                ALTER TABLE monitor_sample ADD CONSTRAINT uq_monitor_sample_day UNIQUE (monitor_id, day);
            END IF;
        END $$;
    """)
    op.execute("UPDATE system_change SET status = 'completed' "
               "WHERE status = 'deployed' AND source <> 'emergency' AND significance = 'minor'")


def downgrade() -> None:
    op.execute("ALTER TABLE monitor_sample DROP CONSTRAINT IF EXISTS uq_monitor_sample_day")
    op.execute("DROP INDEX IF EXISTS uq_validation_open_per_system")
