# Baza wiedzy: edycja w panelu operatora

Panel operatora ma zakładkę „Baza wiedzy”: CMS poradników publikowanych na stronie produktu. W usłudze VAGLIO zespół
edytuje w nim poradniki z `vaglio.one/baza-wiedzy` i `vaglio.one/en/knowledge-base`. Zmiana treści nie wymaga commita ani wdrożenia. CMS ma statusy, kontrolę wersji,
kopię roboczą w przeglądarce i przekierowania po zmianie adresu.

## Jak to działa

```
panel operatora  ──zapis/publikacja──▶  platform-api (rola vaglio_platform) ──▶ kb_article, kb_revision, kb_redirect
                                                                                     │
strona produktu  ◀──okresowo: GET <APP_URL>/api/public/kb ◀── api (rola vaglio_app, tylko widoki)
   └─ zmiana treści → build strony (prerender)
```

1. Redaktor zapisuje wersję roboczą (`draft`). Strona się nie zmienia.
2. „Opublikuj” sprawdza komplet pól PL i EN, kopiuje wersję roboczą do `published` i dopisuje wersję do historii
   (`kb_revision`, tylko dopisywanie).
3. `GET /api/public/kb` zwraca wyłącznie opublikowane artykuły i przekierowania (widoki `kb_public_article`,
   `kb_public_redirect`). Odpowiedź ma ETag i 30 s pamięci podręcznej.
4. Strona produktu okresowo pobiera treść, porównuje ją z ostatnio zbudowaną i przy zmianie buduje się od nowa
   z prerenderem. Nieudany build zostawia działającą wersję. Inna strona może czytać to samo publiczne API.

## Statusy i operacje

| Status | Na stronie | Skąd |
|---|---|---|
| Szkic | nie | nowy artykuł, jeszcze nie publikowany |
| Opublikowany | tak | „Opublikuj” |
| Ukryty | nie (adres pokazuje stronę „nie znaleziono”) | „Ukryj na stronie”; wraca przez „Opublikuj” |

- „Zmiany czekają na publikację”: wersja robocza różni się od opublikowanej. „Odrzuć zmiany” przywraca opublikowaną.
- Historia: każda publikacja to wersja. „Przywróć do wersji roboczej” kopiuje ją do wersji roboczej; stronę zmienia
  dopiero publikacja.
- Kontrola wersji: zapis z nieaktualną wersją daje 409 z informacją, kto i kiedy zmienił artykuł. Kopia robocza zostaje
  w przeglądarce (sessionStorage), panel ostrzega przed zamknięciem karty z niezapisanymi zmianami.
- Zmiana adresu (slug) opublikowanego artykułu tworzy przekierowanie 301 ze starego adresu. Adresy muszą być unikalne
  w obrębie języka (także wobec wersji roboczych innych artykułów).
- Usunąć można tylko szkic. Opublikowany artykuł się ukrywa.
- Każda operacja trafia do `platform_audit` (`kb.create`, `kb.save`, `kb.publish`, `kb.unpublish`, `kb.discard`,
  `kb.restore`, `kb.delete`).

## Format treści: Bloki albo Markdown

Przełącznik „Bloki | Markdown” jest nad polem treści, osobno dla PL i EN. Strona renderuje oba formaty.

- Bloki → Markdown: konwersja bez strat, po potwierdzeniu.
- Markdown → bloki: panel wymienia, co zniknie (np. pogrubienia, linki, nagłówki ###), i pyta o zgodę.

Konwencje Markdown:

| Zapis | Wynik |
|---|---|
| `## Tytuł sekcji {#kotwica}` | sekcja w spisie treści; bez `{#…}` kotwica powstaje z tytułu |
| `### Podtytuł` | nagłówek wewnątrz sekcji |
| `> [!NOTE]` / `> [!WARNING]` w pierwszej linii cytatu | ramka informacji / ostrzeżenia |
| `![Podpis](shot:registry)` | zrzut modułu (klucze jak w blokach) |
| `![Tytuł kroku](step:add-1)` | wycinek ekranu kroku |
| lista numerowana z `**Tytuł**`, opisem, `*Gdzie: …*` | kroki |

Bezpieczeństwo: markdown-it z `html: false`, tokeny zamieniane na elementy React (bez `dangerouslySetInnerHTML`).
HTML w treści jest zwykłym tekstem. Linki tylko `http(s)`, `mailto`, ścieżki względne i `#`; zewnętrzne dostają
`target="_blank" rel="noopener noreferrer"`. Obrazki tylko z kluczy `shot:`/`step:`. API odrzuca nieznane pola,
znaki sterujące i dokumenty powyżej 400 kB.

## Uprawnienia

- Zapis: tylko `platform-api` (Cloudflare Access + konto `vaglio-admin` z TOTP, nagłówek `X-Vaglio-Admin`, kontrola
  Origin). Rola `vaglio_platform` ma prawa do tabel `kb_*` (to treść zespołu, nie dane klientów); `kb_revision` tylko
  SELECT/INSERT, wyzwalacz blokuje zmiany i usuwanie.
- Odczyt publiczny: rola `vaglio_app` widzi tylko widoki z opublikowaną treścią, nie tabele, i nie ma
  dostępu do tabel `kb_*`.

## Pliki

- API: `api/app/kb.py` (walidacja), `api/app/platform_kb.py` (panel), `api/app/routers/public.py` (`/public/kb`),
  migracja `api/alembic/versions/0017_kb_cms.py` (tabele, widoki, przeniesienie 6 poradników z `api/app/kb_seed.json`).
  Migracja `0021_kb_validation_guides.py` publikuje trzy poradniki o metodyce walidacji (`api/app/kb_guides_0021.json`)
  z pierwszą wersją w historii; nie nadpisuje istniejącego klucza i pomija poradnik, którego adres jest zajęty.
  Migracja `0022_kb_guides_oversight.py` w ten sam sposób publikuje dziesięć poradników (`api/app/kb_guides_0022.json`):
  pięć przypadków walidacji w grupie `validation`, pięć w nowej grupie `oversight` („Nadzór i zgodność”) oraz siedem
  studiów przypadków incydentów AI w grupie `cases` („Incydenty i wnioski”).
- Grupy spisu: `start`, `validation`, `oversight`, `cases` („Incydenty i wnioski”, studia przypadków w formacie Markdown). Lista jest w trzech miejscach aplikacji, które trzeba zmieniać razem:
  `api/app/kb.py` (`GROUPS`), `web/src/admin/kb/types.ts` i `web/src/admin/api.ts` (`KB_GROUP_LABEL`). Strona, która
  czyta `/api/public/kb`, musi znać nową grupę, zanim pojawi się ona w aplikacji.
- Panel: `web/src/admin/KbList.tsx`, `KbEditor.tsx`, `KbBlocks.tsx`, `kbConvert.ts`.
- Podgląd w panelu: `web/src/admin/kb/` (`GuideBody.tsx`, `markdown.ts`, `types.ts`, `landing.css`), kopia
  komponentów artykułu ze strony produktu, żeby podgląd wyglądał jak opublikowana strona.

## Wdrożenie i utrzymanie

Kolejność przy pierwszym wdrożeniu: najpierw aplikacja (migracja 0017 przenosi poradniki do bazy, panel dostaje
zakładkę), potem strona, która od tej chwili pobiera treść z `/api/public/kb`.

- Brak odpowiedzi API: strona zostaje przy ostatniej pobranej treści.
- Reguły ochrony przed botami (np. Cloudflare) mogą blokować pobieranie z serwera strony. Jeśli log pokazuje 403,
  dodaj wyjątek dla adresu serwera strony i ścieżki `/api/public/kb`.
