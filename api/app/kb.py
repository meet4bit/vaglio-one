"""Treść Bazy wiedzy: struktura dokumentu, walidacja i odczyt publiczny (migracja 0017, docs/KB-CMS.md).

Artykuł ma dokument PL i EN. Każdy dokument ma format wybrany przez redaktora:
- "blocks": sekcje z blokami (akapit, lista, kroki, ramka, tabela, zrzut), czysty tekst renderowany przez Reacta;
- "markdown": tekst Markdown renderowany bez surowego HTML (markdown-it z html: false, web/src/pages/kb/markdown.tsx).
API nie produkuje HTML. Sprawdza tylko kształt, długości i słowniki (zrzuty, grupy, tony ramek), więc żadna treść
nie wychodzi poza znane typy bloków. Zapis wersji roboczej jest pobłażliwy (puste pola wolno zostawić na później),
publikacja wymaga kompletnych obu języków.
"""

import hashlib
import json
import re
from typing import Annotated, List, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

LANGS = ("pl", "en")
GROUPS = ("start", "validation", "oversight", "cases")
# Zrzuty z web/public/media: ShotKey i StepShotKey w web/src/pages/kb/types.ts
SHOT_KEYS = ("dashboard", "registry", "intake", "risks", "validation", "exceptions", "vendors", "impact", "changes",
             "monitoring", "incidents", "evidence")
STEP_SHOT_KEYS = ("add-1", "add-2", "add-3", "add-4", "risk-1", "risk-2", "risk-3", "risk-4", "risk-5", "risk-6",
                  "risk-7", "risk-8", "risk-9", "saas-1", "saas-2", "saas-3")
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SECTION_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MAX_DOC_BYTES = 400_000
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean(value: str) -> str:
    """Bez znaków sterujących (poza nową linią i tabulatorem) i z ujednoliconymi końcami wierszy."""
    return _CONTROL.sub("", value.replace("\r\n", "\n").replace("\r", "\n"))


def _t(max_length: int):
    return Annotated[str, StringConstraints(max_length=max_length)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Step(_Strict):
    title: _t(300) = ""
    body: _t(5000) = ""
    where: _t(300) | None = None
    shot: Literal[STEP_SHOT_KEYS] | None = None  # type: ignore[valid-type]


class PBlock(_Strict):
    p: _t(5000)


class ListBlock(_Strict):
    list: Annotated[List[_t(2000)], Field(max_length=60)]


class StepsBlock(_Strict):
    steps: Annotated[list[Step], Field(max_length=40)]


class NoteBlock(_Strict):
    note: _t(3000)
    tone: Literal["info", "warn"] | None = None


class Table(_Strict):
    head: Annotated[list[_t(300)], Field(max_length=8)]
    rows: Annotated[list[Annotated[list[_t(1500)], Field(max_length=8)]], Field(max_length=80)]


class TableBlock(_Strict):
    table: Table


class ShotBlock(_Strict):
    shot: Literal[SHOT_KEYS]  # type: ignore[valid-type]
    caption: _t(500) = ""


Block = PBlock | ListBlock | StepsBlock | NoteBlock | TableBlock | ShotBlock


class Section(_Strict):
    id: _t(80) = ""
    title: _t(300) = ""
    blocks: Annotated[list[Block], Field(max_length=120)] = []


class Doc(_Strict):
    slug: _t(120) = ""
    short: _t(80) = ""
    h1: _t(200) = ""
    metaTitle: _t(90) = ""
    description: _t(260) = ""
    lead: _t(2000) = ""
    audience: _t(300) = ""
    minutes: int = Field(default=5, ge=1, le=180)
    format: Literal["blocks", "markdown"] = "blocks"
    sections: Annotated[list[Section], Field(max_length=60)] = []
    markdown: _t(150_000) = ""


class Content(_Strict):
    group: Literal[GROUPS] = "start"  # type: ignore[valid-type]
    position: int = Field(default=100, ge=0, le=100_000)
    pl: Doc = Field(default_factory=Doc)
    en: Doc = Field(default_factory=Doc)


class KbInvalid(ValueError):
    def __init__(self, code: str, params: dict | None = None):
        super().__init__(code)
        self.code = code
        self.params = params or {}


def _clean_all(value):
    if isinstance(value, str):
        return clean(value)
    if isinstance(value, list):
        return [_clean_all(v) for v in value]
    if isinstance(value, dict):
        return {k: _clean_all(v) for k, v in value.items()}
    return value


def parse(raw: dict) -> dict:
    """Wersja robocza: poprawny kształt i limity. Zwraca znormalizowany słownik (format wybiera jedno z pól treści)."""
    if not isinstance(raw, dict):
        raise KbInvalid("kb_invalid")
    try:
        content = Content.model_validate(_clean_all(raw))
    except ValidationError as exc:
        loc = ".".join(str(x) for x in exc.errors()[0]["loc"]) if exc.errors() else ""
        raise KbInvalid("kb_invalid", {"field": loc}) from None
    data = content.model_dump(exclude_none=True)
    for lang in LANGS:
        doc = data[lang]
        if doc["format"] == "markdown":
            doc["sections"] = []
        else:
            doc["markdown"] = ""
    if len(json.dumps(data, ensure_ascii=False).encode()) > MAX_DOC_BYTES:
        raise KbInvalid("kb_too_large")
    return data


REQUIRED = ("slug", "short", "h1", "metaTitle", "description", "lead", "audience")


def check_publishable(data: dict) -> None:
    """Publikacja: oba języki kompletne, poprawne slugi i identyfikatory sekcji, niepusta treść."""
    for lang in LANGS:
        doc = data[lang]
        for field in REQUIRED:
            if not doc[field].strip():
                raise KbInvalid("kb_incomplete", {"lang": lang, "field": field})
        if not SLUG_RE.fullmatch(doc["slug"]) or len(doc["slug"]) < 3:
            raise KbInvalid("kb_slug_invalid", {"lang": lang})
        if doc["format"] == "markdown":
            if not doc["markdown"].strip():
                raise KbInvalid("kb_incomplete", {"lang": lang, "field": "markdown"})
            continue
        if not doc["sections"]:
            raise KbInvalid("kb_incomplete", {"lang": lang, "field": "sections"})
        seen: set[str] = set()
        for i, s in enumerate(doc["sections"]):
            if not SECTION_ID_RE.fullmatch(s["id"]) or s["id"] in seen:
                raise KbInvalid("kb_section_id_invalid", {"lang": lang, "section": i + 1})
            seen.add(s["id"])
            if not s["title"].strip() or not s["blocks"]:
                raise KbInvalid("kb_incomplete", {"lang": lang, "field": "sections", "section": i + 1})


def empty_draft(group: str = "start", position: int = 100) -> dict:
    return parse({"group": group, "position": position})


# --- Odczyt publiczny ------------------------------------------------------------------------------------

def public_payload(articles: list[tuple[str, dict, object]], redirects: list[tuple[str, str, str]]) -> dict:
    """Treść dla budowy landingu: opublikowane artykuły w kolejności grup i pozycji oraz przekierowania.

    Format jak web/src/pages/kb/content.json (KbContent w types.ts)."""
    out = []
    for key, pub, published_at in articles:
        out.append({"key": key, "group": pub["group"], "position": pub["position"],
                    "publishedAt": published_at.isoformat() if hasattr(published_at, "isoformat") else published_at,
                    "pl": pub["pl"], "en": pub["en"]})
    out.sort(key=lambda a: (GROUPS.index(a["group"]) if a["group"] in GROUPS else 99, a["position"], a["key"]))
    live = {a["key"] for a in out}
    reds = sorted(({"lang": lang, "from": slug, "key": key} for lang, slug, key in redirects if key in live),
                  key=lambda r: (r["lang"], r["from"]))
    return {"version": 1, "articles": out, "redirects": reds}


def etag(payload: dict) -> str:
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return '"' + hashlib.sha256(body).hexdigest()[:32] + '"'
