"""Utwardzenia po audycie bezpieczeństwa z 5 grudnia 2026 r.

- Jedna osoba zatwierdza zmianę awaryjną najwyżej raz, a decyzja o wyjątku ma jedno miejsce na rolę i jedną na osobę
  (SOD-12, SOD-06). Regułę sprawdza kod pod blokadą wiersza; indeks unikalny jest drugą linią obrony. Gdy baza ma
  już powtórzenia, indeks nie powstaje (komunikat w logu migracji), żeby migracja nie zatrzymała wdrożenia.
- Tabele tylko do dopisywania: blokada także dla TRUNCATE (wyzwalacz wierszowy go nie obejmuje).
- Widoki bazy wiedzy z security_barrier: warunek z zapytania nie wykona się przed filtrem statusu.
- Rola panelu: transakcja bezczynna dłużej niż 5 minut jest zamykana, więc otwartego biletu eksportu nie da się
  przetrzymać i użyć dużo później.

Revision ID: 0023
"""
import sqlalchemy as sa
from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None

UNIQUE = [
    ("change_approval_one_per_person", "change_approval", "change_id, principal_id"),
    ("exception_decision_one_per_slot", "exception_decision", "exception_id, slot"),
    ("exception_decision_one_per_person", "exception_decision", "exception_id, principal_id"),
]


def upgrade() -> None:
    bind = op.get_bind()
    for name, table, cols in UNIQUE:
        dup = bind.execute(sa.text(f"SELECT 1 FROM {table} GROUP BY {cols} HAVING count(*) > 1 LIMIT 1")).scalar()
        if dup:
            print(f"[0023] pominięto indeks {name}: tabela {table} zawiera powtórzenia ({cols})")
            continue
        op.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS {name} ON {table} ({cols})")

    tables = bind.execute(sa.text(
        "SELECT c.relname FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid "
        "WHERE t.tgname = c.relname || '_append_only' AND NOT t.tgisinternal")).scalars().all()
    for table in tables:
        op.execute(f'DROP TRIGGER IF EXISTS {table}_no_truncate ON "{table}"')
        op.execute(f'CREATE TRIGGER {table}_no_truncate BEFORE TRUNCATE ON "{table}" '
                   f"FOR EACH STATEMENT EXECUTE FUNCTION forbid_change()")

    op.execute("ALTER VIEW kb_public_article SET (security_barrier = true)")
    op.execute("ALTER VIEW kb_public_redirect SET (security_barrier = true)")
    op.execute("ALTER ROLE vaglio_platform SET idle_in_transaction_session_timeout = '5min'")


def downgrade() -> None:
    bind = op.get_bind()
    op.execute("ALTER ROLE vaglio_platform RESET idle_in_transaction_session_timeout")
    op.execute("ALTER VIEW kb_public_redirect SET (security_barrier = false)")
    op.execute("ALTER VIEW kb_public_article SET (security_barrier = false)")
    tables = bind.execute(sa.text(
        "SELECT c.relname FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid "
        "WHERE t.tgname = c.relname || '_no_truncate' AND NOT t.tgisinternal")).scalars().all()
    for table in tables:
        op.execute(f'DROP TRIGGER IF EXISTS {table}_no_truncate ON "{table}"')
    for name, _, _ in UNIQUE:
        op.execute(f"DROP INDEX IF EXISTS {name}")
