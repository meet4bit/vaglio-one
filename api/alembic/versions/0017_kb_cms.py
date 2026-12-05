"""CMS Bazy wiedzy w panelu zespołu VAGLIO, opis: docs/KB-CMS.md.

Artykuł (kb_article) ma wersję roboczą (draft) i opublikowaną (published), obie jako JSON:
    {"group": "start", "position": 10, "pl": {...}, "en": {...}}
Dokument językowy: slug, short, h1, metaTitle, description, lead, audience, minutes, format ("blocks" albo
"markdown"), sections (bloki) albo markdown. Strukturę sprawdza API panelu (app/kb.py), nie baza.

Uprawnienia:
- vaglio_platform (panel) czyta i zapisuje tabele CMS. To treść zespołu VAGLIO, nie dane klientów.
- vaglio_app (API aplikacji i demo) nie ma praw do tabel. Czyta wyłącznie widoki kb_public_article
  i kb_public_redirect: same opublikowane artykuły, bez wersji roboczych, historii i autorów zmian.
- kb_revision (historia publikacji) jest tylko do dopisywania.

Na start migracja przenosi sześć poradników z web/src/pages/kb (app/kb_seed.json) jako opublikowane bloki.

Revision ID: 0017
"""
import json
from pathlib import Path

from alembic import op
from sqlalchemy import text

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None

SEED = Path(__file__).resolve().parents[2] / "app" / "kb_seed.json"
TABLES = ("kb_article", "kb_revision", "kb_redirect")


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS kb_article (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            key varchar(60) NOT NULL UNIQUE CONSTRAINT ck_kb_article_key CHECK (key ~ '^[A-Za-z0-9-]{2,60}$'),
            status varchar(12) NOT NULL DEFAULT 'draft'
                CONSTRAINT ck_kb_article_status CHECK (status IN ('draft', 'published', 'hidden')),
            draft jsonb NOT NULL,
            published jsonb,
            published_at timestamptz,
            version integer NOT NULL DEFAULT 1,
            created_at timestamptz NOT NULL DEFAULT now(),
            created_by varchar(200) NOT NULL,
            updated_at timestamptz NOT NULL DEFAULT now(),
            updated_by varchar(200) NOT NULL,
            CONSTRAINT ck_kb_article_published CHECK (status = 'draft' OR (published IS NOT NULL AND published_at IS NOT NULL))
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS kb_revision (
            id bigserial PRIMARY KEY,
            article_id uuid NOT NULL REFERENCES kb_article(id),
            content jsonb NOT NULL,
            published_at timestamptz NOT NULL DEFAULT now(),
            published_by varchar(200) NOT NULL
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_kb_revision_article ON kb_revision (article_id, id)")
    # Stary adres artykułu po zmianie sluga: 301 na bieżący adres (cel liczony przy odczycie, bez łańcuchów)
    op.execute("""
        CREATE TABLE IF NOT EXISTS kb_redirect (
            lang varchar(2) NOT NULL CONSTRAINT ck_kb_redirect_lang CHECK (lang IN ('pl', 'en')),
            from_slug varchar(120) NOT NULL CONSTRAINT ck_kb_redirect_slug CHECK (from_slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
            article_id uuid NOT NULL REFERENCES kb_article(id) ON DELETE CASCADE,
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (lang, from_slug)
        )
    """)
    op.execute("DROP TRIGGER IF EXISTS kb_revision_append_only ON kb_revision")
    op.execute("CREATE TRIGGER kb_revision_append_only BEFORE UPDATE OR DELETE ON kb_revision "
               "FOR EACH ROW EXECUTE FUNCTION forbid_change()")

    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"DROP POLICY IF EXISTS platform_all ON {table}")
        op.execute(f"CREATE POLICY platform_all ON {table} TO vaglio_platform USING (true) WITH CHECK (true)")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON kb_article TO vaglio_platform")
    op.execute("GRANT SELECT, INSERT ON kb_revision TO vaglio_platform")
    op.execute("GRANT SELECT, INSERT, DELETE ON kb_redirect TO vaglio_platform")
    op.execute("GRANT USAGE, SELECT ON SEQUENCE kb_revision_id_seq TO vaglio_platform")

    # Widoki właściciela tabel: jedyna droga do treści dla vaglio_app (strona publiczna)
    op.execute("""
        CREATE OR REPLACE VIEW kb_public_article AS
            SELECT key, published, published_at FROM kb_article WHERE status = 'published'
    """)
    op.execute("""
        CREATE OR REPLACE VIEW kb_public_redirect AS
            SELECT r.lang, r.from_slug, a.key FROM kb_redirect r JOIN kb_article a ON a.id = r.article_id
            WHERE a.status = 'published'
    """)
    op.execute("REVOKE ALL ON kb_public_article, kb_public_redirect FROM PUBLIC")
    op.execute("GRANT SELECT ON kb_public_article, kb_public_redirect TO vaglio_app, vaglio_platform")

    bind = op.get_bind()
    if bind.execute(text("SELECT count(*) FROM kb_article")).scalar():
        return
    seed = json.loads(SEED.read_text(encoding="utf-8"))
    for a in seed["articles"]:
        content = json.dumps({"group": a["group"], "position": a["position"], "pl": a["pl"], "en": a["en"]},
                             ensure_ascii=False)
        row = bind.execute(text("""
            INSERT INTO kb_article (key, status, draft, published, published_at, created_by, updated_by)
            VALUES (:key, 'published', CAST(:c AS jsonb), CAST(:c AS jsonb), :at, 'migracja 0017', 'migracja 0017')
            RETURNING id
        """), {"key": a["key"], "c": content, "at": a["publishedAt"]}).scalar()
        bind.execute(text("""
            INSERT INTO kb_revision (article_id, content, published_at, published_by)
            VALUES (:id, CAST(:c AS jsonb), :at, 'migracja 0017')
        """), {"id": row, "c": content, "at": a["publishedAt"]})


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS kb_public_redirect")
    op.execute("DROP VIEW IF EXISTS kb_public_article")
    op.execute("DROP TABLE IF EXISTS kb_redirect")
    op.execute("DROP TABLE IF EXISTS kb_revision")
    op.execute("DROP TABLE IF EXISTS kb_article")
