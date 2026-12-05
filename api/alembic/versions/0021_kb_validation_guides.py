"""Baza wiedzy: trzy poradniki o metodyce walidacji (app/kb_guides_0021.json), opublikowane.

Metodyka walidacji, scenariusze testowe i narzędzia. Treść zatwierdzona do publikacji 5 grudnia 2026 r. Migracja
zapisuje je tak jak 0017: artykuł opublikowany i pierwsza wersja w historii (kb_revision). Na stronę trafiają przy
najbliższej synchronizacji bazy wiedzy (docs/KB-CMS.md). Artykuł o tym samym kluczu nie jest nadpisywany, a poradnik,
którego adres (slug) jest już zajęty przez inny artykuł, zostaje pominięty: migracja nie zmienia treści edytowanej
w panelu i nie tworzy dwóch artykułów pod jednym adresem.

Revision ID: 0021
"""
import json
from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None

GUIDES = Path(__file__).resolve().parents[2] / "app" / "kb_guides_0021.json"
AUTHOR = "migracja 0021"


def _slug_taken(bind, lang: str, slug: str) -> bool:
    return bool(bind.execute(sa.text(f"""
        SELECT 1 FROM kb_article
        WHERE draft->'{lang}'->>'slug' = :s OR published->'{lang}'->>'slug' = :s
        UNION ALL SELECT 1 FROM kb_redirect WHERE lang = :lang AND from_slug = :s
        LIMIT 1
    """), {"s": slug, "lang": lang}).scalar())


def upgrade() -> None:
    bind = op.get_bind()
    for a in json.loads(GUIDES.read_text(encoding="utf-8"))["articles"]:
        if bind.execute(sa.text("SELECT 1 FROM kb_article WHERE key = :k"), {"k": a["key"]}).scalar():
            continue
        if any(_slug_taken(bind, lang, a[lang]["slug"]) for lang in ("pl", "en")):
            print(f"[0021] pominięto {a['key']}: adres zajęty przez inny artykuł")
            continue
        content = json.dumps({"group": a["group"], "position": a["position"], "pl": a["pl"], "en": a["en"]},
                             ensure_ascii=False)
        row = bind.execute(sa.text("""
            INSERT INTO kb_article (key, status, draft, published, published_at, created_by, updated_by)
            VALUES (:key, 'published', CAST(:c AS jsonb), CAST(:c AS jsonb), now(), :by, :by)
            RETURNING id
        """), {"key": a["key"], "c": content, "by": AUTHOR}).scalar()
        bind.execute(sa.text("""
            INSERT INTO kb_revision (article_id, content, published_at, published_by)
            VALUES (:id, CAST(:c AS jsonb), now(), :by)
        """), {"id": row, "c": content, "by": AUTHOR})


def downgrade() -> None:
    # Historia wersji jest tylko do dopisywania, więc opublikowanego artykułu nie da się usunąć: migracja go ukrywa
    # (jak „Ukryj na stronie” w panelu), i tylko wtedy, gdy nikt go nie zmieniał po migracji.
    keys = [a["key"] for a in json.loads(GUIDES.read_text(encoding="utf-8"))["articles"]]
    op.get_bind().execute(sa.text("""
        UPDATE kb_article SET status = 'hidden', updated_at = now()
        WHERE key = ANY(:keys) AND status = 'published' AND updated_by = :by
    """), {"keys": keys, "by": AUTHOR})
