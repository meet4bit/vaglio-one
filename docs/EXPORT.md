# Eksport danych organizacji (JSON i CSV)

Eksport realizuje obietnice z dokumentów prawnych usługi VAGLIO (Regulamin i Umowa powierzenia):
- Regulamin pkt 7.5a: przekazanie Treści w Stanie ograniczonym licencji;
- Regulamin pkt 15.5: przez 60 dni po zakończeniu umowy;
- Umowa powierzenia § 10.2: zwrot danych przed usunięciem.

Brak eksportu był ryzykiem R1 w ocenie prawnej.

**Kto uruchamia:** operator w panelu operatora, na karcie organizacji: „Eksport danych (JSON / CSV)”. Panel wymaga sesji Cloudflare Access i konta panelu z TOTP. Klient nie uruchamia eksportu sam. Zespół przekazuje plik upoważnionej osobie klienta razem z sumą SHA-256 pliku.

**Kod:**

| Plik | Zawartość |
|---|---|
| `api/app/export.py` | lista tabel, zapis JSON i ZIP z CSV, SHA-256, sprawdzenie łańcuchów |
| `api/app/platform_export.py` | trasy panelu |
| `api/alembic/versions/0016_tenant_export.py` | tabela `data_export` i funkcje bazy |
| `web/src/admin/DataExport.tsx` | karta w panelu |
| `api/tests/test_export.py` (repozytorium vaglio-demo) | testy |

## 1. Zakres: które tabele

Eksport obejmuje jedną organizację (dzierżawcę), czyli wszystkie wiersze z jej `tenant_id` w 29 tabelach:

| Grupa | Tabele |
|---|---|
| Organizacja i osoby | `tenant` (nazwa, identyfikator, sektor, NIP, apetyt na ryzyko), `principal` (osoby: e-mail, imię i nazwisko, stanowisko, rola, linia obrony, uprawnienia, aktywność), `legal_acceptance` (akceptacje Regulaminu i Umowy powierzenia) |
| Dostawcy | `vendor`, `contract` |
| Rejestr systemów AI | `ai_system`, `system_relation`, `business_process`, `process_link`, `ai_bom_version` |
| Ryzyka | `risk` |
| Walidacje | `validation`, `plan_metric`, `run`, `metric_result`, `signature`, `finding`, `evidence_record` (rekordy dowodowe z łańcuchem SHA-256) |
| Odstępstwa | `policy_exception`, `exception_decision` |
| Monitoring | `monitor`, `monitor_sample`, `integration_key` |
| Incydenty | `incident`, `incident_classification` |
| Zmiany | `system_change`, `change_gate`, `change_approval` |
| Dziennik audytu | `audit_event` (łańcuch SHA-256, w tym wpis o samym eksporcie) |

**Pomijane kolumny.** Są to dane uwierzytelniania, nie Treści klienta:
- `principal.idp_subject`: identyfikator konta logowania w Firebase Auth;
- `integration_key.key_hash`: skrót SHA-256 klucza integracji. Pozostałe dane klucza zostają: nazwa, prefiks, daty i kto wydał.

**Pomijane tabele z `tenant_id`.** To dane VAGLIO o kliencie, nie Treści:
- `license`: okresy licencji;
- `license_notice`: wysłane przypomnienia;
- `platform_audit`: dziennik panelu zespołu.

Formularzy strony produktu (zgłoszenia kontaktowe) aplikacja nie obsługuje; migracja 0018 usuwa ich dawne tabele `demo_request` i `contact_request` z bazy aplikacji.

**Pliki i kopie poza bazą nie wchodzą do eksportu.** Kotwice łańcuchów w magazynie z blokadą usuwania (`app/anchor.py`) zawierają tylko numery i skróty, a nie Treści. Aplikacja nie przechowuje załączników: dowody są rekordami w bazie.

Test `test_every_tenant_table_is_exported_or_excluded` nie przepuści nowej tabeli z `tenant_id`, która nie trafi ani do eksportu, ani do listy wyjątków z uzasadnieniem. Biała lista jest w dwóch miejscach: `EXPORT_TABLES` w `app/export.py` i funkcja SQL w migracji. Pilnuje tego `test_migration_whitelist_matches_module`. Nowa tabela w eksporcie wymaga nowej migracji z `CREATE OR REPLACE FUNCTION platform_export_rows`.

## 2. Dostęp do danych: wybrany wariant

Rola panelu `vaglio_platform` nie ma uprawnień do tabel z Treściami (migracja 0013), a RLS działa per dzierżawca. Rozważone warianty:

| Wariant | Ocena |
|---|---|
| A. Proces panelu dostaje poświadczenia `vaglio_app` i robi `SET app.tenant_id` | **Odrzucony.** Panel na stałe mógłby czytać i zmieniać treści każdej organizacji, bez śladu w bazie. Byłoby to stałe rozszerzenie uprawnień i zaprzeczenie rozdzielenia ról z migracji 0013. |
| B. Funkcja `SECURITY DEFINER` z biletem i wymuszonym śladem | **Wybrany.** |
| C. Zadanie w tle (proces z `vaglio_app`), plik w magazynie | **Odrzucony teraz.** Zespół i tak musi pobrać plik, żeby go przekazać, więc trzeba by udostępnić panelowi magazyn plików. Kopie Treści leżałyby w magazynie (retencja, kolejny zbiór danych do usunięcia). Wariant wymaga też zmian infrastruktury w `deploy/`. Wrócimy do niego, gdy eksport przestanie się mieścić w jednym żądaniu albo gdy klient ma pobierać plik sam. |

**Jak działa wariant B (migracja 0016):**

1. `platform_export_begin(tenant, osoba, format)` w jednej transakcji:
   - zakłada bilet w tabeli `data_export` (tylko do dopisywania; panel ma do niej SELECT, ale zapis tylko przez funkcję);
   - dopisuje zdarzenie `platform.data_export` do łańcucha dziennika audytu klienta. Format i skrót są takie same jak w `app/ledger.py`, z tą samą blokadą doradczą. Zdarzenie widzi audytor organizacji.

   Panel dopisuje też `tenant.data_export` do dziennika panelu i zatwierdza transakcję.
2. `platform_export_open(bilet)` otwiera bilet w transakcji odczytu, tylko gdy spełnione są wszystkie warunki:
   - bilet założono we **wcześniejszej, zatwierdzonej transakcji**. Wycofanie transakcji nie może więc zabrać śladu, a odczyt bez śladu jest niemożliwy;
   - od założenia biletu minęło najwyżej **10 minut**;
   - transakcja ma poziom REPEATABLE READ, czyli jedną migawkę dla wszystkich tabel;
   - bilet nie był jeszcze otwarty. Otwarcie zapisuje się w `data_export_use` z numerem transakcji, a drugie otwarcie kończy się błędem `export_ticket_used`.
3. `platform_export_rows(bilet, tabela)` zwraca wiersze jednej tabeli jako JSON:
   - tylko w transakcji, która otworzyła bilet;
   - tylko dla tabel z białej listy; nazwy tabel i kolumn są stałymi w SQL, a parametr tylko wybiera gałąź `CASE`;
   - wyłącznie wiersze organizacji z biletu.
4. Po zapisaniu pliku panel dopisuje `tenant.data_export_done` z SHA-256 pliku, rozmiarem i liczbą wierszy. Po błędzie dopisuje `tenant.data_export_failed`.

**Co to zmienia w uprawnieniach.** Rola `vaglio_platform` nadal nie ma SELECT na żadnej tabeli z Treściami (sprawdzają to testy). Dostała wyłącznie `EXECUTE` na trzech funkcjach. Każdy odczyt Treści przez panel jest więc z konstrukcji poprzedzony trwałym wpisem w dzienniku klienta i w dzienniku panelu. Rola aplikacji `vaglio_app` nie ma uprawnień do tych funkcji.

`platform_export_begin` działa tylko w READ COMMITTED i z `lock_timeout` 10 s. Dzięki temu blokada doradcza łańcucha działa jak w `app/ledger.py`, a długa transakcja aplikacji nie zawiesza panelu. Zdarzenie dopisane w SQL nie dostaje kotwicy od razu, bo kotwice zapisuje proces API po swoich transakcjach. Dostanie ją przy następnym zapisie w dzienniku tej organizacji albo przy zadaniu `python -m app.anchor` w czasie wdrożenia.

Panel na razie zawsze pokazuje „ukończony” dla wygenerowanego pliku. Nieudane próby są w dzienniku panelu (`tenant.data_export_failed`), ale nie na liście eksportów organizacji.

**Znane ograniczenie.** Adres osoby w bilecie podaje proces panelu po sprawdzeniu Cloudflare Access i konta panelu, a baza nie może go sprawdzić sama. Wycofany odczyt zwalnia bilet: można go otworzyć ponownie w oknie 10 minut, a ślad z kroku 1 zostaje. Ktoś, kto przejmie proces panelu (sesja Access, konto panelu z TOTP i serwer), może wyeksportować dane dowolnej organizacji. Nie zrobi tego jednak niezauważenie: każdy eksport zostawia wpis widoczny dla klienta, którego panel nie może usunąć (`forbid_change`). Następnym krokiem może być zatwierdzanie eksportu przez drugą osobę z zespołu albo przez administratora klienta.

## 3. Formaty

### JSON: jeden plik

`vaglio-eksport-<slug>-<RRRRMMDD-GGMM>.json`, UTF-8:

```
{"metadata": {...}, "tables": {"tenant": [...], "principal": [...], ..., "audit_event": [...]}, "integrity": {...}}
```

**`metadata`:**
- `format` = `vaglio-tenant-export`, `format_version` = 1;
- `schema_version`: wersja migracji bazy, np. `0016`;
- `export_id`;
- `generated_at`, `requested_at` (UTC);
- `requested_by`: adres osoby z zespołu;
- `tenant`: identyfikator, nazwa, slug;
- lista tabel i pomijanych kolumn.

**`tables`:** każda tabela to tablica wierszy (obiekt na wiersz, nazwy kolumn jak w bazie).
- Kolejność wierszy: `id`, a w `evidence_record` pole `seq`.
- Daty są w UTC, w formacie ISO 8601.
- Tablice zapisane są w postaci kanonicznej: klucze posortowane, bez spacji, UTF-8.

**`integrity`:**
- `tables_sha256`: SHA-256 każdej tabeli, równy SHA-256 tekstu jej tablicy w pliku. Klient może go przeliczyć jako `sha256(json.dumps(rows, sort_keys=True, separators=(",", ":"), ensure_ascii=False))`.
- `rows`: liczby wierszy.
- `content_sha256` = SHA-256 z linii `tabela:sha256\n` w kolejności tabel.
- `chains`: wynik sprawdzenia łańcuchów dziennika audytu i rekordów dowodowych na wyeksportowanych wierszach: `valid`, `checked`, `head`. `valid` dotyczy samego łańcucha, bez kotwic spoza bazy (rozdz. 4).

### CSV: ZIP z plikiem na tabelę

`vaglio-eksport-<slug>-<RRRRMMDD-GGMM>.zip`:

| Plik | Zawartość |
|---|---|
| `tables/<tabela>.csv` | jedna tabela na plik, także pusta (wtedy sam nagłówek) |
| `manifest.json` | metadane jak w JSON, a dla każdego pliku: tabela, liczba wierszy, kolumny, opis i SHA-256; `content_sha256`, wynik sprawdzenia łańcuchów |
| `SHA256SUMS` | sumy plików CSV i manifestu; sprawdzenie: `sha256sum -c SHA256SUMS` |
| `README.txt` | opis plików, przepis na weryfikację łańcuchów i opis ochrony przed formułami |

Zasady zapisu plików CSV:
- UTF-8 z BOM (polskie znaki w Excelu), przecinek jako separator, cudzysłowy zgodnie z RFC 4180, końce linii CRLF;
- puste pole oznacza NULL, wartości logiczne to `true`/`false`;
- listy i obiekty (np. `details`, `payload`, `capabilities`) zapisane są jako JSON kanoniczny.

**Ochrona przed formułami (CSV injection).** Pliki mogą być otwierane w Excelu podwójnym kliknięciem, a komórka zaczynająca się od `=` mogłaby wtedy zostać wykonana jako formuła. Dlatego:
- wartość **tekstowa** zaczynająca się od `=`, `+`, `-`, `@`, tabulatora, powrotu karetki albo apostrofu dostaje na początku apostrof (`'`), który Excel ukrywa i traktuje komórkę jak tekst;
- liczby (także ujemne, np. `-0.5`), wartości logiczne i pola JSON zostają bez zmian;
- zapis jest odwracalny: wartość z bazy to komórka tekstowa bez jednego apostrofu z początku. Apostrof na początku oryginalnej wartości też dostaje dodatkowy apostrof, więc reguła nie myli się dla tekstów zaczynających się od `'`.

Reguła jest opisana w `manifest.json` (`csv_formula_escaping`) i w `README.txt`. SHA-256 w `SHA256SUMS` dotyczą plików już z apostrofami. Plik JSON zawiera wartości bez tej ochrony i jest formatem odniesienia.

### SHA-256 całego pliku

SHA-256 pliku (JSON albo ZIP) jest w kilku miejscach:
- w nagłówku odpowiedzi `X-Export-SHA256`;
- we wpisie `tenant.data_export_done` w dzienniku panelu;
- w historii eksportów na karcie organizacji;
- na ekranie zaraz po pobraniu.

Zespół przekazuje go klientowi osobnym kanałem niż plik, na przykład w treści e-maila, gdy plik idzie linkiem.

## 4. Integralność: jak klient sprawdza dane

**Łańcuch dziennika audytu** (`audit_event`, w kolejności `id`):

```
hash_i = SHA-256(prev_hash_i + JSON_kanoniczny({tenant_id, at, actor_id, action, object_type, object_id, decision, details}))
prev_hash_1 = "0" * 64,  prev_hash_i = hash_(i-1)
```

- `at` jest w UTC, w formacie Pythona `datetime.isoformat()` (np. `2026-12-03T10:15:30.123456+00:00`). Bez części ułamkowej, gdy mikrosekundy są równe 0.
- JSON kanoniczny ma posortowane klucze, nie ma spacji, a znaki są w UTF-8 bez `\u`.

**Łańcuch rekordów dowodowych** (`evidence_record`, w kolejności `seq`):

```
payload_sha256 = SHA-256(JSON_kanoniczny(payload)),  record_sha256 = SHA-256(prev_sha256 + payload_sha256)
```

Przykład weryfikacji w Pythonie, na pliku JSON:

```python
import hashlib, json
from datetime import datetime, timezone
c = lambda o: json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
h = lambda s: hashlib.sha256(s.encode()).hexdigest()
doc = json.load(open("vaglio-eksport.json", encoding="utf-8"))
prev = "0" * 64
for e in doc["tables"]["audit_event"]:
    body = {k: e[k] for k in ("tenant_id", "actor_id", "action", "object_type", "object_id", "decision", "details")}
    body["at"] = datetime.fromisoformat(e["at"]).astimezone(timezone.utc).isoformat()
    assert e["prev_hash"] == prev and e["hash"] == h(prev + c(body)), e["id"]
    prev = e["hash"]
print("łańcuch dziennika spójny, koniec:", prev)
```

**Ograniczenie.** Spójny łańcuch dowodzi, że wiersze nie były zmieniane pojedynczo. Nie wyklucza jednak przeliczenia całego łańcucha przez kogoś z dostępem właściciela bazy. Rozstrzygają to kotwice poza bazą (`app/anchor.py`). Proces panelu nie ma kluczy do kotwic, więc eksport ich nie sprawdza. Kotwice sprawdza audytor klienta w aplikacji (Dziennik audytu → weryfikacja, `/v1/admin/audit/verify`), zanim licencja przejdzie w Stan ograniczony. Później na prośbę klienta sprawdza je zespół (`python -m app.anchor verify`). Ostatni `head` łańcucha z eksportu można porównać z wynikiem tej weryfikacji.

## 5. Stan licencji, rozmiar, wydajność

- **Licencja.** Panel nie podlega `app/license.py`, więc eksport działa w każdym stanie: aktywna, karencja, zawieszona, ograniczona, bez licencji i po jej wygaśnięciu. Test `test_export_works_when_license_restricted` to sprawdza.
- **Strumieniowanie i limit.**
  - Wiersze płyną z bazy kursorem po stronie serwera, porcjami po 500. Funkcja `platform_export_rows` (PL/pgSQL, `RETURN QUERY`) zbiera jednak wynik jednej tabeli po stronie bazy, zanim go odda. Przy obecnych rozmiarach to nieistotne. Przy dużych tabelach (np. `monitor_sample` z lat) trzeba przejść na eksport w tle albo na funkcję zwracającą kursor.
  - Plik powstaje w pliku tymczasowym: do 16 MB w pamięci, większy na dysku. Panel wysyła go strumieniowo, z `Content-Length`.
  - Eksport nie ma limitu rozmiaru dla organizacji: obejmuje wszystkie dane, tak jak obiecuje Regulamin (pkt 15.6). Jedyną granicą jest miejsce na plik tymczasowy, czyli wolne miejsce w katalogu tymczasowym minus rezerwa `EXPORT_DISK_RESERVE_BYTES` (domyślnie 2 GB, dla bazy i reszty serwera). `EXPORT_MAX_BYTES` > 0 dodaje twardy pułap; domyślnie 0, czyli bez pułapu. Funkcja `export_limit()` w `app/export.py`.
  - Gdy miejsca zabraknie, eksport kończy się kodem 507 `export_no_space`, wpisem `tenant.data_export_failed` z powodem `no_disk_space` i błędem w logu. To problem operacyjny zespołu: trzeba zwolnić miejsce albo powiększyć dysk i powtórzyć eksport. Ślad z kroku 1 zostaje.
  - Inne granice przy bardzo dużych eksportach (wiele GB): plik powstaje przed wysłaniem odpowiedzi, a Cloudflare czeka na początek odpowiedzi do 100 s (błąd 524); panel pobiera plik do pamięci przeglądarki (`Blob`). Gdy organizacja zbliży się do ~1 GB eksportu, trzeba przejść na eksport w tle z plikiem do pobrania.
  - Dzisiejsze organizacje mają setki, najwyżej tysiące wierszy: eksport przykładowego banku zajmuje około 0,3 MB w JSON i 0,06 MB w ZIP.
- **Spójność migawki.** Wszystkie tabele są czytane w jednej transakcji REPEATABLE READ, więc eksport to stan bazy z jednej chwili, także przy aktywnej licencji. Funkcja `platform_export_open` to wymusza.
- **Równoległe eksporty.** Nie ma limitu. Każdy zajmuje wątek procesu panelu i miejsce na swój plik tymczasowy. Przy obecnej liczbie osób w zespole to akceptowalne.

## 6. Opis do Regulaminu i Umowy powierzenia

Proponowany tekst (do redakcji prawnej):

> Na wniosek Klienta Usługodawca przekazuje Klientowi kopię wszystkich Treści Organizacji zapisanych w Serwisie, w formacie JSON (jeden plik) albo CSV (archiwum ZIP z jednym plikiem na każdą tabelę danych), według wyboru Klienta. Kopia obejmuje: dane Organizacji, konta Użytkowników (bez danych logowania), akceptacje dokumentów, rejestr systemów AI wraz z powiązaniami, procesami i wersjami AI-BOM, dostawców i umowy z dostawcami, ryzyka, walidacje wraz z planami, przebiegami, wynikami, podpisami, ustaleniami i rekordami dowodowymi, odstępstwa i decyzje, kontrole i wyniki monitoringu, klucze integracji (bez skrótów kluczy), incydenty i ich klasyfikacje, zmiany systemów z bramkami i zatwierdzeniami oraz dziennik audytu. Do kopii Usługodawca dołącza sumy kontrolne SHA-256 oraz opis, który pozwala Klientowi samodzielnie sprawdzić integralność dziennika audytu i rekordów dowodowych. Eksport przygotowuje zespół Usługodawcy; każdy eksport jest zapisywany w dzienniku audytu Organizacji (kto i kiedy). Przekazanie jest możliwe niezależnie od stanu licencji, w tym w Stanie ograniczonym i w okresie 60 dni po zakończeniu Umowy.

Kopia nie obejmuje:
- danych rozliczeniowych licencji;
- dziennika czynności zespołu Usługodawcy w panelu administracyjnym;
- identyfikatorów kont w usłudze uwierzytelniania;
- skrótów kluczy integracji.
