"""CMS Bazy wiedzy w panelu zespołu (/platform/kb/*), docs/KB-CMS.md.

Te same dwie warstwy uwierzytelnienia i ochrona zapisu co reszta panelu (get_pctx z platform_api). Każda zmiana
trafia do platform_audit. Tabele z migracji 0017 obsługujemy przez SQL (bez modeli ORM: 0001 zakłada tabele
z Base.metadata, a kształt tabel CMS ustala tylko migracja).

Przebieg pracy redaktora:
    zapis (PUT)       wersja robocza obu języków; strona się nie zmienia
    publikacja        kompletna wersja robocza staje się opublikowaną, wpis w historii (kb_revision);
                      zmiana sluga zostawia przekierowanie 301 ze starego adresu
    ukrycie           artykuł znika ze strony, wersje zostają (ponowna publikacja go przywraca)
    odrzucenie zmian  wersja robocza wraca do opublikowanej
    przywrócenie      wersja z historii trafia do wersji roboczej (trzeba ją opublikować)
Każdy zapis podaje `version` z odczytu; inna wersja w bazie oznacza zmianę kogoś innego (409 kb_conflict).
Strona produktu pobiera opublikowaną treść z GET /public/kb przy swojej budowie.
"""
import json
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import text

from app import kb
from app.platform_api import PCtx, PlatformError, get_pctx

router = APIRouter(prefix="/platform/kb", tags=["platform-kb"])

# Publikacje są rzadkie: jedna naraz, żeby sprawdzenie unikalności slugów i przekierowania były spójne
PUBLISH_LOCK = "SELECT pg_advisory_xact_lock(hashtext('kb:publish'))"
COLS = "id, key, status, draft, published, published_at, version, created_at, created_by, updated_at, updated_by"


def _invalid(exc: kb.KbInvalid) -> PlatformError:
    err = PlatformError(422, exc.code)
    err.detail["params"] = exc.params
    return err


def _row(ctx: PCtx, article_id: uuid.UUID, lock: bool = False):
    row = ctx.db.execute(text(f"SELECT {COLS} FROM kb_article WHERE id = :id" + (" FOR UPDATE" if lock else "")),
                         {"id": article_id}).mappings().first()
    if row is None:
        raise PlatformError(404, "not_found")
    return row


def _check_version(row, expected: int) -> None:
    if row["version"] != expected:
        err = PlatformError(409, "kb_conflict")
        err.detail["params"] = {"by": row["updated_by"], "at": row["updated_at"].isoformat()}
        raise err


def _summary(doc: dict | None) -> dict | None:
    if not doc:
        return None
    return {lang: {"h1": doc[lang]["h1"], "slug": doc[lang]["slug"], "format": doc[lang]["format"]} for lang in kb.LANGS}


def _list_row(r) -> dict:
    draft, pub = r["draft"], r["published"]
    return {
        "id": str(r["id"]), "key": r["key"], "status": r["status"], "version": r["version"],
        "group": draft["group"], "position": draft["position"],
        "draft": _summary(draft), "published": _summary(pub),
        "changed": pub is not None and draft != pub,
        "published_at": r["published_at"].isoformat() if r["published_at"] else None,
        "updated_at": r["updated_at"].isoformat(), "updated_by": r["updated_by"],
    }


def _full(ctx: PCtx, r) -> dict:
    revs = ctx.db.execute(text("SELECT id, published_at, published_by FROM kb_revision WHERE article_id = :id "
                               "ORDER BY id DESC LIMIT 50"), {"id": r["id"]}).mappings().all()
    return {**_list_row(r), "draft": r["draft"], "published": r["published"],
            "created_at": r["created_at"].isoformat(), "created_by": r["created_by"],
            "revisions": [{"id": x["id"], "published_at": x["published_at"].isoformat(),
                           "published_by": x["published_by"]} for x in revs]}


class ArticleIn(BaseModel):
    group: str = "start"
    position: int | None = Field(default=None, ge=0, le=100_000)


class DraftIn(BaseModel):
    version: int
    draft: dict


class VersionIn(BaseModel):
    version: int


class RestoreIn(BaseModel):
    version: int
    revision_id: int


def _update(ctx: PCtx, article_id, **fields) -> None:
    sets = ", ".join(f"{k} = CAST(:{k} AS jsonb)" if k in ("draft", "published") else f"{k} = :{k}" for k in fields)
    params = {k: json.dumps(v, ensure_ascii=False) if k in ("draft", "published") and v is not None else v
              for k, v in fields.items()}
    ctx.db.execute(text(f"UPDATE kb_article SET {sets}, version = version + 1, updated_at = now(), "
                        "updated_by = :actor WHERE id = :id"), {**params, "actor": ctx.actor, "id": article_id})


# --- Trasy -----------------------------------------------------------------------------------------------

@router.get("/articles")
def list_articles(ctx: PCtx = Depends(get_pctx)):
    rows = ctx.db.execute(text(f"SELECT {COLS} FROM kb_article")).mappings().all()
    out = [_list_row(r) for r in rows]
    out.sort(key=lambda a: (kb.GROUPS.index(a["group"]) if a["group"] in kb.GROUPS else 99, a["position"], a["key"]))
    return out


@router.get("/articles/{article_id}")
def get_article(article_id: uuid.UUID, ctx: PCtx = Depends(get_pctx)):
    return _full(ctx, _row(ctx, article_id))


@router.post("/articles", status_code=201)
def create_article(body: ArticleIn, ctx: PCtx = Depends(get_pctx)):
    if body.group not in kb.GROUPS:
        raise PlatformError(422, "kb_invalid")
    position = body.position
    if position is None:
        last = ctx.db.execute(text("SELECT max((draft->>'position')::int) FROM kb_article "
                                   "WHERE draft->>'group' = :g"), {"g": body.group}).scalar()
        position = (last or 0) + 10
    article_id = uuid.uuid4()
    key = f"a-{article_id.hex[:12]}"
    draft = kb.empty_draft(body.group, position)
    ctx.db.execute(text("INSERT INTO kb_article (id, key, status, draft, created_by, updated_by) "
                        "VALUES (:id, :key, 'draft', CAST(:d AS jsonb), :a, :a)"),
                   {"id": article_id, "key": key, "d": json.dumps(draft, ensure_ascii=False), "a": ctx.actor})
    ctx.audit("kb.create", details={"article": key})
    ctx.db.commit()
    return _full(ctx, _row(ctx, article_id))


@router.put("/articles/{article_id}")
def save_draft(article_id: uuid.UUID, body: DraftIn, ctx: PCtx = Depends(get_pctx)):
    try:
        draft = kb.parse(body.draft)
    except kb.KbInvalid as exc:
        raise _invalid(exc) from None
    row = _row(ctx, article_id, lock=True)
    _check_version(row, body.version)
    if draft == row["draft"]:
        return _full(ctx, row)
    _update(ctx, article_id, draft=draft)
    ctx.audit("kb.save", details={"article": row["key"], "title": draft["pl"]["h1"] or row["draft"]["pl"]["h1"]})
    ctx.db.commit()
    return _full(ctx, _row(ctx, article_id))


def _slug_owner(ctx: PCtx, article_id, lang: str, slug: str) -> str | None:
    """Inny artykuł, który ma ten slug w wersji opublikowanej albo roboczej (wtedy publikacja jest zablokowana)."""
    return ctx.db.execute(text(
        "SELECT key FROM kb_article WHERE id <> :id AND (published->:lang->>'slug' = :slug "
        "OR draft->:lang->>'slug' = :slug) LIMIT 1"), {"id": article_id, "lang": lang, "slug": slug}).scalar()


@router.post("/articles/{article_id}/publish")
def publish(article_id: uuid.UUID, body: VersionIn, ctx: PCtx = Depends(get_pctx)):
    ctx.db.execute(text(PUBLISH_LOCK))
    row = _row(ctx, article_id, lock=True)
    _check_version(row, body.version)
    draft = row["draft"]
    try:
        draft = kb.parse(draft)
        kb.check_publishable(draft)
    except kb.KbInvalid as exc:
        raise _invalid(exc) from None
    for lang in kb.LANGS:
        owner = _slug_owner(ctx, article_id, lang, draft[lang]["slug"])
        if owner:
            err = PlatformError(409, "kb_slug_taken")
            err.detail["params"] = {"lang": lang}
            raise err
    prev = row["published"]
    redirects = []
    for lang in kb.LANGS:
        slug = draft[lang]["slug"]
        # Nowy adres zwalnia ewentualne przekierowanie z tego adresu (także cudze, np. po usuniętym artykule)
        ctx.db.execute(text("DELETE FROM kb_redirect WHERE lang = :lang AND from_slug = :slug"),
                       {"lang": lang, "slug": slug})
        old = prev[lang]["slug"] if prev else None
        if old and old != slug and kb.SLUG_RE.fullmatch(old):
            # Rola panelu nie ma UPDATE na kb_redirect: zamiana celu to usunięcie i nowy wiersz
            ctx.db.execute(text("DELETE FROM kb_redirect WHERE lang = :lang AND from_slug = :slug"),
                           {"lang": lang, "slug": old})
            ctx.db.execute(text("INSERT INTO kb_redirect (lang, from_slug, article_id) VALUES (:lang, :slug, :id)"),
                           {"lang": lang, "slug": old, "id": article_id})
            redirects.append({"lang": lang, "from": old, "to": slug})
    now = datetime.now(UTC)
    _update(ctx, article_id, draft=draft, published=draft, status="published", published_at=now)
    ctx.db.execute(text("INSERT INTO kb_revision (article_id, content, published_at, published_by) "
                        "VALUES (:id, CAST(:c AS jsonb), :at, :a)"),
                   {"id": article_id, "c": json.dumps(draft, ensure_ascii=False), "at": now, "a": ctx.actor})
    ctx.audit("kb.publish", details={"article": row["key"], "title": draft["pl"]["h1"],
                                     "slugs": {lang: draft[lang]["slug"] for lang in kb.LANGS},
                                     "redirects": redirects})
    ctx.db.commit()
    return _full(ctx, _row(ctx, article_id))


@router.post("/articles/{article_id}/unpublish")
def unpublish(article_id: uuid.UUID, body: VersionIn, ctx: PCtx = Depends(get_pctx)):
    row = _row(ctx, article_id, lock=True)
    _check_version(row, body.version)
    if row["status"] != "published":
        raise PlatformError(409, "kb_not_published")
    _update(ctx, article_id, status="hidden")
    ctx.audit("kb.unpublish", details={"article": row["key"], "title": row["published"]["pl"]["h1"]})
    ctx.db.commit()
    return _full(ctx, _row(ctx, article_id))


@router.post("/articles/{article_id}/discard")
def discard(article_id: uuid.UUID, body: VersionIn, ctx: PCtx = Depends(get_pctx)):
    row = _row(ctx, article_id, lock=True)
    _check_version(row, body.version)
    if row["published"] is None:
        raise PlatformError(409, "kb_not_published")
    _update(ctx, article_id, draft=row["published"])
    ctx.audit("kb.discard", details={"article": row["key"]})
    ctx.db.commit()
    return _full(ctx, _row(ctx, article_id))


@router.post("/articles/{article_id}/restore")
def restore(article_id: uuid.UUID, body: RestoreIn, ctx: PCtx = Depends(get_pctx)):
    row = _row(ctx, article_id, lock=True)
    _check_version(row, body.version)
    content = ctx.db.execute(text("SELECT content FROM kb_revision WHERE id = :r AND article_id = :id"),
                             {"r": body.revision_id, "id": article_id}).scalar()
    if content is None:
        raise PlatformError(404, "not_found")
    try:
        draft = kb.parse(content)
    except kb.KbInvalid as exc:
        raise _invalid(exc) from None
    _update(ctx, article_id, draft=draft)
    ctx.audit("kb.restore", details={"article": row["key"], "revision": body.revision_id})
    ctx.db.commit()
    return _full(ctx, _row(ctx, article_id))


@router.get("/articles/{article_id}/revisions/{revision_id}")
def get_revision(article_id: uuid.UUID, revision_id: int, ctx: PCtx = Depends(get_pctx)):
    r = ctx.db.execute(text("SELECT id, content, published_at, published_by FROM kb_revision "
                            "WHERE id = :r AND article_id = :id"), {"r": revision_id, "id": article_id}).mappings().first()
    if r is None:
        raise PlatformError(404, "not_found")
    return {"id": r["id"], "content": r["content"], "published_at": r["published_at"].isoformat(),
            "published_by": r["published_by"]}


@router.delete("/articles/{article_id}")
def delete_article(article_id: uuid.UUID, version: int, ctx: PCtx = Depends(get_pctx)):
    """Usunąć można tylko artykuł nigdy nieopublikowany. Opublikowany się ukrywa (historia zostaje)."""
    row = _row(ctx, article_id, lock=True)
    _check_version(row, version)
    if row["status"] != "draft":
        raise PlatformError(409, "kb_delete_published")
    ctx.db.execute(text("DELETE FROM kb_article WHERE id = :id"), {"id": article_id})
    ctx.audit("kb.delete", details={"article": row["key"], "title": row["draft"]["pl"]["h1"]})
    ctx.db.commit()
    return {"ok": True}
