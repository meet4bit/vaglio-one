<div align="center">

# VAGLIO

**Rejestr, ryzyko i niezależna walidacja systemów AI w jednym zapisie dowodów.**

*al vaglio* (wł.): poddane starannemu sprawdzeniu

[vaglio.one](https://vaglio.one) · [Uruchomienie](#uruchomienie-lokalne) · [Wdrożenie](deploy/README.md) · [Dokumentacja](docs/DEVELOPMENT.md) · [English](#english)

`produkt w przygotowaniu` · `dane demonstracyjne są syntetyczne` · `AGPL-3.0`

</div>

---

![Pulpit VAGLIO z licznikami systemów AI, ryzyk i walidacji](docs/screenshots/module-dashboard-pl.jpg)

## Po co jest VAGLIO

Firmy wprowadzają AI do rekrutacji, obsługi klienta, sprzedaży i procesów wewnętrznych. Zwykle dzieje się to szybciej, niż ktokolwiek prowadzi ich listę. Tymczasem AI Act wchodzi etapami:

| Od kiedy | Co obowiązuje |
|---|---|
| **2 lutego 2025** | zakazane praktyki (art. 5) |
| **2 sierpnia 2026** | obowiązki przejrzystości (art. 50) |
| **2 grudnia 2027** | wymogi dla systemów wysokiego ryzyka z załącznika III, m.in. rekrutacja, ocena pracowników, edukacja, ocena zdolności kredytowej |

Zarząd, audytor i nadzorca (KRiBSI, w finansach także KNF) zadają wtedy te same pytania:

- jakie systemy AI działają w firmie,
- kto za nie odpowiada,
- jakie niosą ryzyko,
- czy ktoś niezależny sprawdził, że działają tak, jak powinny.

VAGLIO odpowiada na nie z jednego miejsca. Każdą odpowiedź da się odtworzyć z zapisanych dowodów.

## Jak to działa

```
 Zgłoszenie  →  Klasyfikacja  →  Ocena ryzyka  →  Plan walidacji  →  Testy  →  Werdykt  →  Wdrożenie  →  Monitoring
 (biznes)       AI Act           macierz 5×5      podpisany przed              dwa          bramki        dryf, incydenty,
                                                  testem                       podpisy      G0–G3         zmiany dostawcy
```

1. **Zarejestruj.** Właściciel biznesowy zgłasza system w kreatorze. Reguły klasyfikacji AI Act podpowiadają, czy chodzi o praktykę zakazaną, system wysokiego ryzyka czy obowiązek przejrzystości. Pomagają też ustalić rolę firmy (dostawca czy podmiot stosujący).
2. **Oceń ryzyko.** Macierz 5×5 pokazuje ryzyko w trzech stanach: inherentnym, bieżącym i docelowym. Akceptacja ryzyka ma właściciela i datę ważności. Po jej upływie wraca jako zadanie.
3. **Zwaliduj niezależnie.** Progi i metryki zapisuje się w planie, który dwie osoby podpisują *przed* testem. Wyniki dostają przedziały ufności. Raport kończy werdykt z akceptacją dwóch osób. Strefa zastrzeżona, w której zbiór holdout jest ukryty przed twórcami systemu, jest w przygotowaniu.
4. **Pilnuj po wdrożeniu.** Każda zmiana modelu, promptu albo indeksu przechodzi przez AI-BOM i bramki wdrożeniowe. Monitoring porównuje wyniki dzienne z progiem. Incydent od razu ma zegary terminów z RODO i AI Act, a w finansach także z DORA.

## Moduły

| | Moduł | Co daje |
|---|---|---|
| 🗂️ | **Rejestr systemów AI** | karta systemu, właściciele, historia zmian; rejestr zbudowany na wzorcu CMDB |
| 📝 | **Zgłoś system AI** | kreator w 4 krokach z regułami klasyfikacji (art. 5, art. 6 ust. 3, zał. III, art. 50) |
| 🔗 | **Powiązania i wpływ** | graf dostawca → model → system AI → proces; scenariusze „co jeśli”, np. wycofanie modelu albo awaria dostawcy |
| 🤝 | **Dostawcy i umowy** | krytyczność, terminy umów, strategia wyjścia |
| 🎯 | **Ryzyka** | macierz 5×5 w trzech stanach, alerty, akceptacje z datą ważności |
| ✅ | **Walidacje** | plan z metrykami z biblioteki, podpisy „czterech oczu”, przedział Wilsona, ustalenia, werdykt |
| ⚖️ | **Wyjątki i akceptacje** | odstępstwa z terminem, decyzje osób uprawnionych, wygasanie i odwołanie |
| 🔄 | **Zmiany i AI-BOM** | wersjonowany AI-BOM, ocena istotności zmiany, bramki G0–G3, zmiana awaryjna |
| 📈 | **Monitoring** | dryf i kanarki względem progu, wykres 30 dni, incydent prosto z alertu |
| 🚨 | **Incydenty** | równoległa klasyfikacja RODO / AI Act (i DORA w finansach) z zegarami terminów |
| 🧾 | **Raporty i dowody** | rekordy dowodowe w łańcuchu skrótów SHA-256 z weryfikacją |
| 📚 | **Biblioteki** | szablony metryk i słowniki (m.in. OWASP LLM Top 10); strefa zastrzeżona z korpusami ataków w przygotowaniu |

<table>
<tr>
<td width="50%"><img src="docs/screenshots/module-risks-pl.jpg" alt="Macierz ryzyka 5×5 w VAGLIO"></td>
<td width="50%"><img src="docs/screenshots/module-validation-pl.jpg" alt="Walidacja z przedziałami ufności w VAGLIO"></td>
</tr>
<tr>
<td align="center"><sub>Ryzyka: macierz 5×5 w trzech stanach</sub></td>
<td align="center"><sub>Walidacja: wyniki z przedziałami ufności</sub></td>
</tr>
</table>

## Co wyróżnia VAGLIO

- **Dowód zamiast deklaracji.** Dziennik audytu i rekordy dowodowe są tylko do dopisywania. Każdy wpis zawiera skrót poprzedniego. Końce łańcucha są kotwiczone poza bazą danych, więc przepisanie historii wychodzi przy weryfikacji.
- **Niezależność drugiej linii.** Progi ustala walidator i podpisuje je przed testem; twórcy systemu ich nie zmieniają. Zasady rozdziału obowiązków (SoD) sprawdza serwer przy każdym żądaniu.
- **Jeden wynik, dwa języki.** Zarząd i biznes widzą wynik prostym językiem, bez statystyki. Walidator widzi metryki, przedziały ufności i liczność próby.
- **Zbudowane wokół polskich regulacji.** Wspólna podstawa dla każdej firmy to AI Act, RODO, polska ustawa o systemach SI (KRiBSI) i ISO/IEC 42001. W sektorze finansowym dochodzą DORA i Rekomendacja W UKNF. Interfejs działa po polsku i po angielsku.
- **Dla każdej firmy, która buduje albo kupuje AI.** Obejmuje HR i rekrutację, finanse i ubezpieczenia, ochronę zdrowia, edukację, handel, administrację i producentów oprogramowania. Sektor organizacji decyduje, czy aplikacja pokazuje wymogi DORA.

> VAGLIO porządkuje pracę i dowody. Nie zastępuje porady prawnej i sam z siebie nie sprawia, że firma spełnia wymogi przepisów.

## Role w aplikacji

| Rola | Typowa osoba | Co robi w VAGLIO |
|---|---|---|
| Właściciel biznesowy | kierownik procesu | zgłasza system, odpowiada na pytania, akceptuje zmiany |
| Zespół AI | twórcy i integratorzy | prowadzi AI-BOM i zmiany; nie ustala progów walidacji |
| Walidator 2. linii | zespół walidacji modeli, ryzyko | planuje i prowadzi walidację, wydaje werdykt |
| Ryzyko i bezpieczeństwo | CRO, CISO | akceptuje ryzyka i wyjątki, prowadzi incydenty |
| Audyt i zarząd | audyt wewnętrzny, członkowie zarządu | widok portfela, dziennik audytu, weryfikacja dowodów |

Szczegóły ról są w [bazie wiedzy](https://vaglio.one/baza-wiedzy).

## Stan produktu

VAGLIO jest **w przygotowaniu**. Nie działa jeszcze u żadnego klienta.

- Wersja demonstracyjna zawiera wszystkie moduły z tabeli powyżej i działa wyłącznie na danych syntetycznych.
- **Silnik testów nie jest jeszcze podłączony.** Chodzi o wywołania systemu pod testem i sędziów LLM. Wyniki wpisuje się ręcznie.
- **Pakiety dokumentów dla KNF i KRiBSI są w przygotowaniu.**

Wersja demo bez instalacji: [vaglio.one/demo](https://vaglio.one/demo). Rozmowa o pilotażu: [formularz kontaktowy](https://vaglio.one/kontakt).

## Technologia

| Warstwa | Technologia |
|---|---|
| Interfejs | React 19, TypeScript, Vite, TanStack Query, react-i18next (PL i EN) |
| API | Python 3.12, FastAPI, SQLAlchemy 2, Alembic |
| Dane | PostgreSQL 17 z Row-Level Security: dane każdej organizacji odizolowane na poziomie bazy |
| Logowanie | Firebase Authentication / Identity Platform z obowiązkowym TOTP (lokalnie emulator) |
| Dowody | łańcuch SHA-256 w bazie i kotwice w magazynie WORM (S3 Object Lock albo bucket z blokadą) |
| Opcjonalnie | Resend (e-mail), Sentry (błędy), Plausible (analityka bez ciasteczek), Cloudflare Access (panel operatora) |
| Uruchamianie | Docker Compose; obrazy bez roota, porty tylko na `127.0.0.1` |

## Uruchomienie lokalne

### Wymagania

- Docker Desktop (macOS, Windows z WSL 2) albo Docker Engine 24+ z Compose v2 (Linux).
- Około 4 GB wolnej pamięci RAM dla kontenerów i 5 GB miejsca na obrazy.
- Wolne porty na `127.0.0.1`: 5173 (aplikacja), 8001 (API), 5440 (PostgreSQL), 9099 i 4000 (emulator logowania).
- Node.js ani Python nie są potrzebne: wszystko działa w kontenerach.

Lokalnie nie potrzebujesz konta Firebase ani chmury: logowanie obsługuje emulator, kotwice trafiają do katalogu w wolumenie, a e-maile do logu API.

### Szybki start

```bash
git clone https://github.com/meet4bit/vaglio-one.git
cd vaglio-one
cp .env.example .env
./start.sh
```

Pierwsze uruchomienie buduje obrazy (kilka minut). Aplikacja startuje pusta: bez organizacji, osób i danych przykładowych. Pierwszą organizację i jej administratora zakłada:

```bash
./start.sh admin ty@example.com "Moja organizacja"
```

Zaproszenie nie wychodzi lokalnie e-mailem: jego treść z linkiem do ustawienia hasła pojawia się w wyniku polecenia (i w logu API przy kolejnych zaproszeniach). Po ustawieniu hasła administrator zaprasza resztę zespołu w aplikacji. Opcjonalny trzeci argument to sektor organizacji: `bank`, `financial` albo `other` (domyślnie); od niego zależy, czy aplikacja pokazuje rejestr informacji DORA i odwołania do Rekomendacji W.

Adresy:

| Co | Adres |
|---|---|
| Aplikacja | http://localhost:5173 |
| API i dokumentacja OpenAPI | http://localhost:8001/docs |
| Konta w emulatorze logowania | http://localhost:4000/auth |

Bez `./start.sh` (np. na Windows bez powłoki sh) wystarczy `docker compose up -d --build`.

| Komenda | Działanie |
|---|---|
| `./start.sh logs` | start i podgląd logów |
| `./start.sh stop` | zatrzymanie (dane zostają) |
| `./start.sh reset` | usunięcie danych; następny start to znowu pusta aplikacja |
| `./start.sh prod` | podgląd produkcyjnego buildu frontu na http://localhost:8088 |

### Testy i dane przykładowe

To repozytorium zawiera samą aplikację. Testy API i e2e, dane przykładowe (fikcyjny bank i sieć handlowa z kontami dla każdej roli), nagrania i wersja demo z [vaglio.one/demo](https://vaglio.one/demo) są w osobnym repozytorium meet4bit/vaglio-demo, które buduje się z lokalnego klonu tego repozytorium. Kontrola tłumaczeń działa tutaj: `npm run i18n:check` w `web/`.

Więcej: role, struktura kodu, wielojęzyczność i zabezpieczenia w [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

## Wdrożenie produkcyjne

Do uruchomienia na własnym serwerze potrzebujesz:

- serwera Linux z Dockerem (2 vCPU, 4 GB RAM),
- domeny z TLS,
- projektu Firebase z Identity Platform (hasło i TOTP),
- magazynu obiektów z blokadą usuwania na kotwice dowodów: AWS S3 z Object Lock albo zgodnego z S3, np. Cloudflare R2,
- opcjonalnie: Resend do e-maili, Sentry, Cloudflare Access dla panelu operatora.

API w trybie `APP_ENV=prod` odmawia startu z konfiguracją deweloperską (emulator, lokalne hasła, brak kotwic WORM).

Krok po kroku: [deploy/README.md](deploy/README.md). Przykład [docker-compose.prod.yml](deploy/docker-compose.prod.yml), [zmienne](deploy/.env.example) i [nginx](deploy/nginx-host.example.conf).

Najważniejsze przełączniki:

| Zmienna | Domyślnie | Znaczenie |
|---|---|---|
| `APP_URL` | wymagana w produkcji | publiczny adres aplikacji, linki w zaproszeniach |
| `LICENSE_ENFORCEMENT` | `false` | licencje organizacji z okresem karencji, trybem tylko do odczytu i przypomnieniami; własna instalacja zwykle ich nie potrzebuje |
| `LEGAL_ENFORCEMENT` | `false` | akceptacja regulaminu i umowy powierzenia operatora usługi; włączona tylko w usłudze VAGLIO |
| `ANCHOR_SINK`, `ANCHOR_LOCK` | wymagane w produkcji | magazyn kotwic łańcuchów dowodów |
| `MAIL_FROM`, `MAIL_REPLY_TO`, `MAIL_OPERATOR` | neutralne | nadawca i stopka e-maili |

Pełna lista zmiennych: [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md#konfiguracja-produkcyjna).

## Struktura repozytorium

| Katalog | Zawartość |
|---|---|
| `api/` | API (FastAPI): model danych, polityka uprawnień i SoD, reguły AI Act, statystyka walidacji, dziennik dowodów, migracje |
| `web/` | aplikacja (React) i panel operatora (`admin.html`) |
| `db/init/` | role bazy przy pierwszym starcie PostgreSQL |
| `auth-emulator/` | emulator Firebase Auth do pracy lokalnej |
| `deploy/` | przykład wdrożenia produkcyjnego |
| `docs/` | dokumentacja deweloperska, eksport danych, CMS bazy wiedzy |

Strona produktu [vaglio.one](https://vaglio.one), testy z wersją demo (vaglio-demo) i konfiguracja serwerów usługi VAGLIO są w osobnych repozytoriach.

## Współtworzenie i bezpieczeństwo

- Błędy i propozycje zmian zgłaszaj w [Issues](https://github.com/meet4bit/vaglio-one/issues). Zespół VAGLIO weryfikuje każde zgłoszenie, a zaakceptowane zmiany wprowadza sam; pull requestów spoza zespołu nie przyjmujemy. Szczegóły: [CONTRIBUTING.md](CONTRIBUTING.md).
- **Podatności zgłaszaj prywatnie** na kontakt@vaglio.one, a nie w publicznym zgłoszeniu: [SECURITY.md](SECURITY.md).
- Nazwy VAGLIO i logo nie wolno używać w celach komercyjnych bez zgody meet4bit: [TRADEMARKS.md](TRADEMARKS.md).

## Licencja

Kod VAGLIO jest udostępniany na licencji **GNU Affero General Public License w wersji 3** (AGPL-3.0-only), pełny tekst w pliku [LICENSE](LICENSE). Copyright © 2026 meet4bit Sp. z o.o.

- Możesz używać, zmieniać i rozpowszechniać kod, także komercyjnie, oraz wdrożyć VAGLIO na własnej infrastrukturze.
- Jeżeli udostępniasz zmienioną wersję innym przez sieć (np. jako usługę), musisz udostępnić jej użytkownikom kod źródłowy tej wersji na tej samej licencji (sekcja 13 AGPL).
- Licencja nie obejmuje nazwy VAGLIO ani logo: nie wolno ich używać w celach komercyjnych bez zgody meet4bit, a wdrożenie lub fork nie może sugerować, że jest usługą meet4bit ([TRADEMARKS.md](TRADEMARKS.md)).
- Samodzielne wdrożenie nie jest usługą meet4bit. Regulamin i umowa powierzenia dotyczą tylko usług świadczonych przez meet4bit (aplikacja app.vaglio.one i usługi dodatkowe).

---

<a id="english"></a>

## English

**VAGLIO** is an AI system register, risk assessment and independent validation tool. Everything it records lands in one evidence log that management, auditors and supervisors can verify.

It is built for any company that builds or buys AI and must show it is in control: in HR, customer service, finance, healthcare, education, retail and the public sector.

- **Register:** a CMDB-style inventory of AI systems with an intake wizard and EU AI Act classification rules.
- **Risk:** a 5×5 matrix in three states (inherent, current, target) and risk acceptances with expiry dates.
- **Validation:**
  - thresholds are pre-registered and signed by two people before testing;
  - results carry confidence intervals;
  - the verdict needs two-person approval.
- **After go-live:** AI-BOM with change gates G0–G3, monitoring against thresholds, incidents with GDPR / AI Act deadline clocks (plus DORA in finance).
- **Evidence:** an append-only audit log with a SHA-256 hash chain anchored outside the database.

The product is in preparation and the demo runs on synthetic data only. VAGLIO organises work and evidence. It is not legal advice and does not by itself make an organisation compliant.

[vaglio.one/en](https://vaglio.one/en) · [Live demo](https://vaglio.one/demo) · [Knowledge base](https://vaglio.one/en/knowledge-base)

### Getting started

Requirements: Docker Desktop or Docker Engine 24+ with Compose v2, about 4 GB of free RAM, and free ports 5173, 8001, 5440, 9099 and 4000 on `127.0.0.1`. You do not need Node.js, Python or a Firebase account locally: sign-in uses the Firebase Auth emulator.

```bash
git clone https://github.com/meet4bit/vaglio-one.git
cd vaglio-one
cp .env.example .env
./start.sh            # or: docker compose up -d --build
```

The app starts empty, with no organisations, people or sample data. Create the first organisation and its administrator with `./start.sh admin you@example.com "My organisation"`: locally the invitation is not emailed, and its text with the set-password link is printed by the command. Then open http://localhost:5173, set the password and invite the rest of the team in the app. The API docs are at http://localhost:8001/docs. Tests, sample data and the live demo live in a separate repository, meet4bit/vaglio-demo. The interface is available in English and Polish. The developer documentation in `docs/` is in Polish.

### Production

For a production deployment you need:

- a Linux server with Docker,
- a domain with TLS,
- a Firebase project with Identity Platform (password and TOTP; MFA is mandatory in production),
- WORM object storage for the evidence-chain anchors (AWS S3 with Object Lock, or an S3-compatible bucket with a bucket lock, such as Cloudflare R2),
- optionally Resend for email, Sentry, and Cloudflare Access for the operator panel.

The API refuses to start in `APP_ENV=prod` with a development configuration. Organisation licences are off by default (`LICENSE_ENFORCEMENT=false`).

See [deploy/README.md](deploy/README.md) and the example [docker-compose.prod.yml](deploy/docker-compose.prod.yml).

### Contributing and security

Report bugs and propose changes in [issues](https://github.com/meet4bit/vaglio-one/issues). The VAGLIO team reviews every issue and implements accepted changes itself; we do not accept pull requests from outside the team ([CONTRIBUTING.md](CONTRIBUTING.md)). Report vulnerabilities privately to kontakt@vaglio.one, not in public issues ([SECURITY.md](SECURITY.md)).

### License

VAGLIO is licensed under the **GNU Affero General Public License v3.0** (AGPL-3.0-only); see [LICENSE](LICENSE). Copyright © 2026 meet4bit Sp. z o.o. You may use, modify and self-host it, including commercially. If you offer a modified version to others over a network, you must make its source code available to them under the same licence (AGPL section 13). The licence does not cover the VAGLIO name or logo, which may not be used for commercial purposes without meet4bit's permission ([TRADEMARKS.md](TRADEMARKS.md)). Self-hosted deployments are not a meet4bit service.

---

<div align="center">
<sub>VAGLIO is a product of <a href="https://meet4bit.eu">meet4bit Sp. z o.o.</a>, Łódź · © 2026 · <a href="LICENSE">AGPL-3.0</a></sub>
</div>
