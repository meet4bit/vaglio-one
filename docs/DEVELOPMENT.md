# VAGLIO: dokumentacja deweloperska

Działająca wersja VAGLIO do uruchomienia na własnym komputerze. Obejmuje rejestr systemów AI, zgłoszenie z klasyfikacją AI Act, dostawców i umowy, ryzyka z macierzą 5×5 oraz walidacje: plan z podpisami, wyniki z przedziałami ufności, ustalenia i werdykt.

Aplikacja startuje pusta: bez organizacji, osób i danych przykładowych (pierwszy administrator niżej).

## Uruchomienie

Wymagany jest Docker Desktop.

```bash
./start.sh
```

| Co | Adres |
|---|---|
| Aplikacja | http://localhost:5173 |
| API i dokumentacja (OpenAPI) | http://localhost:8001/docs |
| Konta logowania (emulator Firebase Auth) | http://localhost:4000/auth |
| PostgreSQL (dla narzędzi SQL) | `localhost:5440`, baza `vaglio` |

Pozostałe komendy:

| Komenda | Działanie |
|---|---|
| `./start.sh logs` | start i podgląd logów |
| `./start.sh stop` | zatrzymanie (dane zostają) |
| `./start.sh admin <e-mail> [organizacja] [sektor]` | pierwsza organizacja i jej administrator; link do ustawienia hasła w wyniku polecenia |
| `./start.sh reset` | usunięcie danych; następny start to znowu pusta aplikacja |
| `./start.sh migrate` | samo zadanie migracji: migracje i kotwice łańcuchów (uruchamia się też automatycznie przed API) |
| `./start.sh prod` | podgląd wersji produkcyjnej frontu (build i nginx z `web/Dockerfile.prod`) na http://localhost:8088 |

`start.sh` usuwa przed startem pliki `._*`. macOS tworzy je na dysku exFAT, a Docker nie potrafi ich odczytać przy budowaniu obrazów. Jeśli uruchamiasz `docker compose` bezpośrednio, usuń je najpierw:

```bash
find . -name '._*' -delete
```

Zmiany w kodzie są widoczne od razu: API przeładowuje się samo, a interfejs odświeża bez restartu.

## Pierwszy administrator i role

Aplikacja startuje pusta. Pierwszą organizację i jej administratora zakłada `./start.sh admin <e-mail> [organizacja] [sektor]` (zadanie `python -m app.accounts create-org` z poświadczeniami właściciela tabel). Lokalnie, bez `RESEND_API_KEY`, wiadomości nie wychodzą: ich treść, razem z linkiem do ustawienia hasła, trafia do wyniku polecenia albo do logu API (`./start.sh logs`). Administrator zaprasza kolejne osoby w Administracji i nadaje im role.

Sektor organizacji (`bank`, `financial`, `other`, migracja 0010) decyduje, czy aplikacja pokazuje rejestr informacji DORA i odwołania do Rekomendacji W. Sektora nie można jeszcze zmienić w interfejsie.

| Rola | Do czego służy |
|---|---|
| właściciel biznesowy, 1. linia | zgłasza i prowadzi własne systemy; wyników walidacji nie widzi przed werdyktem |
| zespół AI, 1. linia | twórca systemów, więc nie może ich walidować (SOD-01) |
| walidator, 2. linia | prowadzi walidacje, podpisuje plan i werdykt jako pierwsza osoba |
| kierownik walidacji, 2. linia | składa drugie podpisy (SOD-02, SOD-04) |
| CRO, CISO (komitet) | ocena i akceptacja ryzyk ponad apetytem, decyzje o odstępstwach (SOD-06), dziennik audytu |
| zgodność i IOD | potwierdza klasyfikację AI Act, klasyfikuje incydenty |
| audytor, 3. linia | czyta wszystko, nic nie zmienia; weryfikuje łańcuchy skrótów |
| zarząd | widok portfela, tylko odczyt |
| administrator | konta i konfiguracja, bez dostępu do treści (SOD-09) |

**Usunięcie systemu:** model ról wyklucza twarde usuwanie dla każdej roli, bo dowody walidacji trzeba przechowywać. „Usunięcie” to wycofanie: kierownik podaje uzasadnienie, system znika z rejestru i liczników, a dane i dowody zostają. Dane fizycznie usuwa tylko polityka retencji.

## Testy, dane przykładowe i wersja demo

Testy API (jednostkowe, integracyjne, maszyny stanów, izolacja RLS) i e2e (Playwright), dane przykładowe z kontami dla każdej roli, scenariusze do przećwiczenia, nagrania filmu i zrzutów oraz publiczna wersja demo są w repozytorium meet4bit/vaglio-demo. Buduje ono obrazy z lokalnego klonu tego repozytorium (katalog obok albo `VAGLIO_ONE_DIR`) i dokłada do nich swój kod, więc ta aplikacja nie zawiera żadnych danych przykładowych.

Tutaj: `npx tsc -b` i `npm run i18n:check` w `web/`.

## Co działa, a co nie

| Moduł | Stan |
|---|---|
| Pulpit, Moje zadania | działa: liczniki, zadania zależne od roli, termin AI Act |
| Systemy AI, karta systemu | działa: filtry, edycja zależna od roli, historia zmian |
| Zgłoś system AI | działa: kreator w 4 krokach, reguły klasyfikacji AI Act (art. 5, art. 6 ust. 3, zał. III, art. 50) |
| Dostawcy i umowy | działa: krytyczność DORA, terminy umów, strategia wyjścia |
| Ryzyka | działa: macierz 5×5 w trzech stanach, alerty, ocena, akceptacja z datą ważności |
| Wyjątki i akceptacje | działa: odstępstwa od wymogu (do 12 mies.) i od blokady po werdykcie negatywnym (do 90 dni, z rewalidacją), decyzje CRO i CISO (SOD-06), wygasanie, odwołanie; zestawienie akceptacji ryzyka |
| Walidacje | działa: plan z metrykami z biblioteki, podpisy 4-eyes, wyniki z przedziałem Wilsona, ustalenia, werdykt |
| Zmiany i AI-BOM | działa: wersje AI-BOM ze skrótem (zakładka w karcie systemu), zgłoszenie zmiany, pytania do właściciela, ocena istotności (art. 3 pkt 23 AI Act), bramki G0–G3 (G2 wymaga walidacji po zmianie i akceptacji biznesowej, SOD-11), zmiana awaryjna przy incydencie z dwiema zgodami (SOD-12), wdrożenie tworzy nową wersję AI-BOM |
| Monitoring | działa: ocena online, dryf i kanarki z wynikami dziennymi względem progu (przedział 95%), wykres 30 dni, alerty, zgłoszenie incydentu z alertu |
| Incydenty | działa: opis prostym językiem, lista działań, równoległa klasyfikacja RODO / DORA / AI Act z zegarami terminów, projekt zgłoszenia do UODO, zamrożenie zmian systemu (SOD-12), zamknięcie przez inną osobę niż prowadzący naprawę (SOD-13) |
| Raporty i dowody | rekordy dowodowe i weryfikacja łańcucha działają; pakiety KNF i KRiBSI jeszcze nie |
| Biblioteki | szablony metryk i słowniki (tylko odczyt); strefa zastrzeżona jeszcze nie |
| Administracja | lista użytkowników z konfliktami SoD, dziennik audytu z weryfikacją; zakładanie kont jeszcze nie |
| Powiązania i wpływ | działa: graf dostawca → model/komponent → system AI → proces banku (z AI-BOM i powiązań), procesy z krytycznością DORA, cztery scenariusze (wycofanie modelu, awaria dostawcy, zmiana indeksu, wygasające umowy) ze skutkami i listą działań |

Silnik testów (wywołania systemu pod testem i sędziów LLM) nie jest podłączony. Wyniki wpisuje się ręcznie, a wyniki dzienne monitoringu przychodzą z integracji albo z ręcznego wpisu.

## Budowa

```
vaglio-one/
├── docker-compose.yml   db (PostgreSQL 17), auth (emulator Firebase Auth), migrate (zadanie migracji), api, web; web-prod (profil prod)
├── start.sh
├── deploy/              przykład wdrożenia produkcyjnego (docker-compose.prod.yml, .env.example, nginx)
├── api/                 Python 3.12, FastAPI, SQLAlchemy 2, Alembic
│   ├── app/
│   │   ├── models.py          model danych (tenant_id w każdej tabeli)
│   │   ├── authz.py           polityka uprawnień: 5 ról, uprawnienia funkcjonalne, SOD-01…06, 11, 12, 13
│   │   ├── classification.py  reguły klasyfikacji AI Act
│   │   ├── stats.py           przedział Wilsona, ocena względem progu, werdykt, liczność próby
│   │   ├── ledger.py          dziennik audytu i rekordy dowodowe z łańcuchem SHA-256
│   │   ├── anchor.py          kotwice końców łańcuchów poza bazą (katalog lokalnie, S3 Object Lock w produkcji)
│   │   ├── accounts.py        zaproszenia i organizacje z wiersza poleceń (create-org)
│   │   └── routers/           endpointy /v1/...
│   └── alembic/versions/      migracje (RLS, tabele tylko do dopisywania)
└── web/                 React 19, TypeScript, Vite, TanStack Query, react-i18next
    ├── src/
    │   ├── locales/pl.json, en.json   tłumaczenia
    │   ├── lib/                       logowanie, klient API, i18n, formatowanie
    │   ├── components/                układ, menu, macierz, wykres przedziału
    │   ├── pages/                     ekrany aplikacji, logowanie, onboarding
    │   └── admin/                     panel operatora (drugi punkt wejścia Vite: admin.html)
    ├── scripts/csp.mjs                nagłówki bezpieczeństwa (CSP) dla nginx przy buildzie
    └── Dockerfile.prod, nginx.conf    obraz produkcyjny frontu
```

**Bezpieczeństwo zaszyte od początku:**
- **Izolacja banków przez Row-Level Security w PostgreSQL.**
  - Aplikacja łączy się rolą `vaglio_app` bez `BYPASSRLS`.
  - Identyfikator banku pochodzi wyłącznie z tokenu (claim `tid`).
- **Uprawnienia sprawdza serwer przy każdym żądaniu.** Ukrycie pozycji w menu to tylko wygoda.
- **Dziennik audytu i rekordy dowodowe są tylko do dopisywania.**
  - Wyzwalacz w bazie blokuje zmiany i usuwanie.
  - Każdy wpis zawiera skrót poprzedniego.
  - Po każdej transakcji, która dopisała wpisy, API zapisuje poza bazą podpisaną kotwicę: numer i skrót końca łańcucha. Weryfikacja (`/v1/admin/audit/verify`, `/v1/evidence/verify`, `python -m app.anchor verify`) porównuje łańcuch z kotwicami, więc przepisania historii nie ukryje nawet przeliczenie całego łańcucha.
- **Poświadczenia właściciela tabel ma tylko zadanie migracji** (`migrate`). Proces API ich nie dostaje i odmówi startu, jeśli je zobaczy.
- **Wyniki monitoringu mają zapisane źródło.** Narzędzie monitoringu wysyła je przez klucz integracji jednego systemu (`POST /v1/integrations/monitoring/{id}/samples`), który wydaje 2. linia albo bezpieczeństwo. Ręcznie wpisuje tylko walidator 2. linii; oceniany zespół nie wpisuje wyników sam.
- **Kontenery API i interfejsu działają bez uprawnień roota**, bez dodatkowych zdolności jądra (`cap_drop`) i z `no-new-privileges`. Porty są wystawione tylko na `127.0.0.1`.

## Wielojęzyczność

- API zwraca wyłącznie kody (statusy, klasy AI Act, obowiązki, kody błędów). Tłumaczy je interfejs.
- Daty, liczby i kwoty formatuje `Intl` według wybranego języka.

**Dodanie języka:**
1. Skopiuj [web/src/locales/pl.json](../web/src/locales/pl.json) do `web/src/locales/<kod>.json` i przetłumacz wartości. Klucze zostają bez zmian.
2. Dopisz język do `LANGUAGES` w [web/src/lib/i18n.ts](../web/src/lib/i18n.ts).
3. Uruchom kontrolę: pokaże brakujące klucze i klucze użyte w kodzie, których nie ma w pliku bazowym.

```bash
docker compose exec web npm run i18n:check
```

Formy liczby mnogiej zapisuje się sufiksami i18next. Po polsku to `_one`, `_few`, `_many` i `_other`, po angielsku `_one` i `_other`.

## Konfiguracja produkcyjna

Wartości domyślne API są bezpieczne dla produkcji. Środowisko lokalne ustawia `APP_ENV=local` w `docker-compose.yml`. Przykład kompletnego wdrożenia: [deploy/README.md](../deploy/README.md).

| Ustawienie | Gdzie | Produkcja |
|---|---|---|
| `APP_ENV` | API | `prod` (domyślnie). API nie wystartuje przy emulatorze Auth, projekcie `demo-*` (projekty Firebase działające tylko z emulatorem), lokalnym haśle bazy, bez `APP_URL` albo bez kotwic w S3 podpisanych kluczem z KMS lub (wariant R2) kluczem `ANCHOR_HMAC_KEY`. Dokumentacja `/docs` jest wtedy wyłączona. |
| `DATABASE_URL` | API | wymagany jawnie (rola `vaglio_app`) |
| `DATABASE_URL_OWNER` | zadanie migracji | tylko w zadaniu `entrypoint.sh migrate` (np. jednorazowe zadanie ECS przed wdrożeniem). Serwer API odmówi startu, jeśli dostanie tę zmienną. |
| `ANCHOR_SINK` | API i zadanie migracji | `s3://<bucket>/<prefiks>`: bucket z Object Lock w trybie COMPLIANCE. Rola API potrzebuje `s3:PutObject`, `s3:PutObjectRetention`, `s3:GetObject` i `s3:ListBucket`, bez `s3:DeleteObject` i `s3:BypassGovernanceRetention`. Lokalnie katalog w wolumenie `anchors`. |
| `ANCHOR_KMS_KEY_ID` | API i zadanie migracji | klucz HMAC w AWS KMS (`HMAC_256`); rola API potrzebuje `kms:GenerateMac` i `kms:VerifyMac`. Lokalnie podpis kluczem z kodu. |
| `ANCHOR_RETENTION_DAYS` | API | retencja kotwic w S3, domyślnie 3650 dni (10 lat, jak rekordy dowodowe) |
| `ANCHOR_S3_ENDPOINT`, `ANCHOR_LOCK=bucket`, `ANCHOR_HMAC_KEY` | API i zadanie migracji | wariant z blokadą całego bucketu, np. Cloudflare R2 (`https://<konto>.r2.cloudflarestorage.com`). Retencję trzyma reguła blokady bucketu (10 lat), więc API nie wysyła `PutObjectRetention`. Podpis kluczem HMAC z sekretu serwera (min. 32 znaki) zamiast KMS. Klucz dostępu R2 tylko do odczytu i zapisu obiektów w jednym buckecie. |
| `APP_URL` | API | publiczny adres aplikacji (linki w zaproszeniach i resetach hasła) |
| `LICENSE_ENFORCEMENT` | API | `false` (domyślnie): bez licencji i przypomnień. `true` włącza licencje organizacji (niżej). |
| `LEGAL_ENFORCEMENT` | API | `false` (domyślnie). `true` tylko w usłudze VAGLIO: administrator akceptuje Regulamin i Umowę powierzenia operatora (`api/app/legal.py`). |
| `FORWARDED_ALLOW_IPS` | API | adres lub podsieć nginx (limity tras publicznych liczą adresy klientów z `X-Forwarded-For`) |
| `docker build --target prod` | obraz API | bez pytest, testów i `--reload` |
| `VAGLIO_ENV` | obraz frontu | `prod` (domyślnie). Build przerywa się przy `VITE_FIREBASE_AUTH_EMULATOR` albo projekcie `demo-*`. `./start.sh prod` buduje z `local`. |

Nagłówki bezpieczeństwa nginx (CSP ze skrótami skryptów inline, HSTS, X-Frame-Options, Permissions-Policy) generuje przy buildzie `web/scripts/csp.mjs`. Testy regresji poprawek są w repozytorium vaglio-demo (`api/tests/test_security_fixes.py`).

### Licencje i panel operatora

Stany licencji organizacji (`api/app/license.py`, liczone od licencji kończącej się najpóźniej):

| Stan | Kiedy | Dostęp |
|---|---|---|
| `active` | do końca licencji | pełny, baner na 30 dni przed końcem |
| `grace` | do miesiąca po końcu | pełny, z banerem |
| `suspended` | od 1 do 3 miesięcy po końcu | tylko odczyt (403 `license_suspended` na zmiany) |
| `restricted` | później albo brak licencji | tylko `/v1/me`, `/v1/admin*`, `/v1/onboarding/*` (403 `license_restricted`) |

Egzekwowanie w `get_ctx` tylko przy `LICENSE_ENFORCEMENT=true` (usługa VAGLIO). Własna instalacja domyślnie działa bez
licencji, a panel operatora pokazuje ich stan informacyjnie. Przypomnienia
(`api/app/reminders.py`, `entrypoint.sh reminders`): 30, 14, 7 i 1 dzień przed końcem, w dniu końca, 7 dni przed zawieszeniem,
przy zawieszeniu, 14 dni przed ograniczeniem i przy ograniczeniu. Każde idzie raz (tabela `license_notice`) do aktywnych
administratorów organizacji z kopią na `MAIL_TEAM_TO`; przy wyłączonym `LICENSE_ENFORCEMENT` zadanie kończy się od razu.

Panel operatora (organizacje, administratorzy, licencje, CMS bazy wiedzy, eksport danych): front `web/admin.html` +
`web/src/admin/` (drugi punkt wejścia Vite), API
`api/app/platform_api.py` (`entrypoint.sh platform`). Ustawienia: `PLATFORM_DATABASE_URL` (rola `vaglio_platform`),
`ACCESS_TEAM_DOMAIN`, `ACCESS_AUD`, `PLATFORM_ORIGIN`, `PLATFORM_ALLOWED_DOMAINS`, `PLATFORM_ALLOWED_EMAILS`,
`PLATFORM_ONLY=true` (proces bez kotwic). Hasło roli ustawia zadanie migracji z `VAGLIO_PLATFORM_PASSWORD` (`app/dbroles.py`).
Logowanie do panelu: Cloudflare Access, potem konto Firebase z rolą `vaglio-admin` (claim `vaglio_admin`, bez `tid`) z TOTP;
ekrany `pages/Login.tsx` (`panel`) i `pages/Onboarding.tsx`. Konta zakłada `python -m app.platform_admins add|disable|list`.
Testy: vaglio-demo, `api/tests/test_platform.py`.

### Kompromis wariantu z blokadą bucketu: klucz HMAC zamiast AWS KMS

Dotyczy każdego wdrożenia z `ANCHOR_LOCK=bucket`. Wariant podstawowy to S3 Object Lock COMPLIANCE i klucz HMAC w AWS KMS, którego nikt nie może odczytać.

- Co zostaje: kotwic nie da się usunąć ani nadpisać do końca retencji (reguła blokady bucketu), więc przepisanie historii w bazie wyjdzie przy weryfikacji.
- Co słabnie: klucz podpisu jest sekretem procesu API, a nie kluczem w KMS. Kto pozna ten sekret, może podpisać nową kotwicę, ale nie usunie starszych, więc rozbieżność zostaje widoczna przy porównaniu wszystkich kotwic.
- Zalecenia: sekret dostępny tylko dla procesu API, klucz dostępu do magazynu bez prawa usuwania, osobny klucz dla każdego środowiska.
- Pełna kontrola: ustawić `ANCHOR_KMS_KEY_ID` (AWS KMS) albo przenieść podpis do zewnętrznej usługi; API przyjmie KMS bez zmian w kodzie.

## Obserwowalność, analityka i e-mail

Wszystkie trzy usługi włączają się wyłącznie zmiennymi środowiskowymi. Bez nich lokalnie i w testach nic nie wychodzi na zewnątrz; lokalnie (`APP_ENV=local`) treść e-maili trafia do logu API.

| Zmienna | Gdzie | Znaczenie |
|---|---|---|
| `VITE_SENTRY_DSN` | build frontu (`Dockerfile.prod`) | DSN projektu Sentry dla frontu. Włącza raportowanie błędów: bez danych osobowych, bez Replay, adresy bez parametrów zapytań (`web/src/lib/sentry.ts`). |
| `VITE_SENTRY_ENV`, `VITE_RELEASE` | build frontu | środowisko (np. `production`, `staging`) i wersja, np. skrót commita |
| `VITE_PLAUSIBLE_DOMAIN` | build frontu | domena w Plausible (analityka bez ciasteczek); dodaje skrypt i otwiera `plausible.io` w CSP (`web/vite.config.ts`) |
| `VITE_SITE_URL` | build frontu | strona organizacji: link przy logowaniu i podgląd bazy wiedzy w panelu (`web/src/lib/site.ts`); pusta ukrywa odnośniki |
| `VITE_FIREBASE_API_KEY`, `VITE_FIREBASE_PROJECT_ID`, `VITE_FIREBASE_AUTH_DOMAIN`, `VITE_FIREBASE_APP_ID` | build frontu | konfiguracja aplikacji webowej z projektu Firebase |
| `SENTRY_DSN`, `SENTRY_ENVIRONMENT`, `RELEASE`, `SENTRY_TRACES_SAMPLE_RATE` | API | projekt Sentry dla API. Bez danych osobowych, treści żądań, ciasteczek i nagłówka `Authorization` (`api/app/main.py`). |
| `RESEND_API_KEY` | API | klucz Resend z prawem wysyłki dla Twojej domeny |
| `MAIL_FROM`, `MAIL_REPLY_TO` | API | nadawca (domyślnie `VAGLIO <noreply@example.com>`) i adres do odpowiedzi; pusty `MAIL_REPLY_TO` usuwa zdania o kontakcie |
| `MAIL_OPERATOR` | API | dane operatora w stopce wiadomości (nazwa, adres); puste: bez tej linii |
| `MAIL_TEAM_TO` | API | skrzynka zespołu operatora na kopie przypomnień o licencjach; bez niej kopia nie wychodzi |
| `SITE_URL` | API | strona operatora w stopce wiadomości i link do polityki prywatności (`/polityka-prywatnosci`, `/en/privacy-policy`); puste: stopka wskazuje `APP_URL` |

**E-maile** (`api/app/mail.py`) mają szablony w kodzie, w kolorach i typografii marki, w wersji PL i EN:
- zaproszenie do organizacji, reset hasła, konto w panelu operatora,
- przypomnienia o licencji i powiadomienie o nowym administratorze,

Podgląd w przeglądarce:

```bash
docker compose exec api python -m app.mail preview /tmp/mail && docker compose cp api:/tmp/mail ./mail-preview
```
