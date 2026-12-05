"""Baza wiedzy: 17 poradników (app/kb_guides_0022.json), opublikowane, oraz grupy „Nadzór i zgodność” i „Incydenty”.

Przypadki walidacji (asystent LLM z RAG, scoring kredytowy, sędzia LLM, równe traktowanie, red teaming) w grupie
„Ocena i walidacja”, nowa grupa „oversight” (istotna zmiana, monitoring, incydenty, ocena dostawcy, FRIA) i nowa grupa
„cases”: siedem studiów przypadków incydentów AI na podstawie publicznych źródeł. Treść
zatwierdzona do publikacji 5 grudnia 2026 r. Zapis jak w 0021: artykuł opublikowany i pierwsza wersja w historii
(kb_revision); artykuł o tym samym kluczu nie jest nadpisywany, a poradnik z zajętym adresem (slug) zostaje pominięty.

Przy okazji poprawia jedno zdanie w poradniku kbSaas (z 0017): bramka G2 dotyczy tylko zmiany istotnej
(GATES_BY_SIGNIFICANCE w routers/changes.py). Tylko gdy artykuł nie był zmieniany w panelu od migracji 0017.

Revision ID: 0022
"""
import json
from pathlib import Path

import sqlalchemy as sa
from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None

GUIDES = Path(__file__).resolve().parents[2] / "app" / "kb_guides_0022.json"
AUTHOR = "migracja 0022"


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
            print(f"[0022] pominięto {a['key']}: adres zajęty przez inny artykuł")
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
    _fix_saas(bind)


SAAS_FIX = [
    ("Walidator oceni istotność, a zmiana znacząca lub istotna wymaga bramki G2, czyli rewalidacji.",
     "Walidator oceni istotność. Zmiana istotna wymaga bramki G2, czyli rewalidacji, a zmiana znacząca przechodzi "
     "bramki G0, G1 i G3."),
    ("A validator assesses significance, and a significant or substantial change requires gate G2, i.e. revalidation.",
     "A validator assesses significance. A substantial change requires gate G2, i.e. revalidation, while a significant "
     "change goes through gates G0, G1 and G3."),
]


def _fix_saas(bind) -> None:
    row = bind.execute(sa.text("""
        SELECT id, published::text AS p FROM kb_article
        WHERE key = 'kbSaas' AND status = 'published' AND updated_by = 'migracja 0017' AND draft = published
    """)).first()
    if not row:
        return
    content = json.loads(row.p)
    text = json.dumps(content, ensure_ascii=False)
    for old, new in SAAS_FIX:
        text = text.replace(old, new)
    if text == json.dumps(content, ensure_ascii=False):
        return
    bind.execute(sa.text("""
        UPDATE kb_article SET draft = CAST(:c AS jsonb), published = CAST(:c AS jsonb), version = version + 1,
               published_at = now(), updated_at = now(), updated_by = :by
        WHERE id = :id
    """), {"id": row.id, "c": text, "by": AUTHOR})
    bind.execute(sa.text("""
        INSERT INTO kb_revision (article_id, content, published_at, published_by)
        VALUES (:id, CAST(:c AS jsonb), now(), :by)
    """), {"id": row.id, "c": text, "by": AUTHOR})


def downgrade() -> None:
    # Historia wersji jest tylko do dopisywania, więc opublikowanego artykułu nie da się usunąć: migracja go ukrywa
    # (jak „Ukryj na stronie” w panelu), i tylko wtedy, gdy nikt go nie zmieniał po migracji. Poprawka kbSaas zostaje
    # (to sprostowanie błędu, jest w historii wersji).
    keys = [a["key"] for a in json.loads(GUIDES.read_text(encoding="utf-8"))["articles"]]
    op.get_bind().execute(sa.text("""
        UPDATE kb_article SET status = 'hidden', updated_at = now()
        WHERE key = ANY(:keys) AND status = 'published' AND updated_by = :by
    """), {"keys": keys, "by": AUTHOR})
