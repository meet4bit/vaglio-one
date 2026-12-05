# Wdrożenie produkcyjne VAGLIO na własnym serwerze

Przykład dla jednego serwera z Dockerem: [`docker-compose.prod.yml`](docker-compose.prod.yml),
[`.env.example`](.env.example) i reverse proxy [`nginx-host.example.conf`](nginx-host.example.conf).
To punkt wyjścia: dostosuj go do swojej infrastruktury i zasad bezpieczeństwa.

## Wymagania

| Element | Minimum | Uwagi |
|---|---|---|
| Serwer | Linux x86-64, 2 vCPU, 4 GB RAM, 20 GB dysku | Docker Engine 24+ z Compose v2; budowa obrazów zajmuje kilka minut |
| Domena i TLS | adres aplikacji, np. `vaglio.example.com` | reverse proxy na hoście (nginx, Caddy, Traefik) albo Cloudflare przed serwerem |
| Logowanie | projekt Firebase z **Identity Platform** | logowanie e-mailem i hasłem, **TOTP włączone** (drugi składnik jest w produkcji obowiązkowy), rejestracja użytkowników wyłączona; Identity Platform wymaga planu Blaze |
| Kotwice łańcuchów | magazyn obiektów z blokadą usuwania (WORM) | AWS S3 z Object Lock (COMPLIANCE) i klucz HMAC w AWS KMS, albo magazyn zgodny z S3 z blokadą bucketu (np. Cloudflare R2) i klucz HMAC w zmiennych |
| E-mail | opcjonalnie [Resend](https://resend.com) | bez klucza zaproszenia i resety hasła trafiają tylko do logu API, więc w praktyce są potrzebne |
| Błędy | opcjonalnie Sentry | osobne DSN dla API i frontu |
| Panel operatora | opcjonalnie Cloudflare Access | zakładanie organizacji, administratorów, licencji i treści bazy wiedzy |

API przy `APP_ENV=prod` odmawia startu z konfiguracją deweloperską: z emulatorem logowania, projektem `demo-*`,
lokalnym hasłem bazy, bez `APP_URL` albo bez kotwic w S3.

## Kroki

1. **Kod i zmienne.**
   ```bash
   git clone https://github.com/meet4bit/vaglio-one.git && cd vaglio-one
   cp deploy/.env.example deploy/.env && chmod 600 deploy/.env
   ```
   Uzupełnij `deploy/.env`: adres aplikacji, hasła bazy (np. `openssl rand -base64 32`), konfigurację Firebase,
   magazyn kotwic i e-mail. Opis zmiennych jest w pliku i w [docs/DEVELOPMENT.md](../docs/DEVELOPMENT.md).
2. **Firebase.** W konsoli Firebase utwórz aplikację webową (wartości `VITE_FIREBASE_*`), włącz Identity Platform,
   logowanie e-mailem i hasłem oraz TOTP, wyłącz samodzielną rejestrację i dodaj domenę aplikacji do autoryzowanych.
   Klucz konta usługi (Admin SDK) zapisz jako `deploy/firebase-sa.json`:
   `sudo chown 10001:10001 deploy/firebase-sa.json && sudo chmod 400 deploy/firebase-sa.json` (10001 to użytkownik obrazu API).
3. **Magazyn kotwic.** Bucket z blokadą usuwania na 10 lat i klucz dostępu tylko do niego. Dla AWS S3 rola API
   potrzebuje `s3:PutObject`, `s3:PutObjectRetention`, `s3:GetObject`, `s3:ListBucket`, `kms:GenerateMac` i
   `kms:VerifyMac`, bez prawa usuwania. Wariant z kluczem HMAC w zmiennych (`ANCHOR_LOCK=bucket`) ma opisany
   kompromis w [docs/DEVELOPMENT.md](../docs/DEVELOPMENT.md#kompromis-wariantu-z-blokadą-bucketu-klucz-hmac-zamiast-aws-kms).
4. **Start.**
   ```bash
   docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env up -d --build
   docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env ps
   ```
   Zadanie `migrate` zakłada schemat, polityki RLS i role bazy, a potem się kończy; `api` i `web` startują po nim.
5. **Reverse proxy i TLS.** Na podstawie `nginx-host.example.conf` i `vaglio-proxy.conf` (za CDN ustaw w nim
   prawdziwy adres klienta, inaczej limity liczą cały brzeg CDN razem): ruch na `127.0.0.1:8080`, nagłówek
   `X-Forwarded-For` z jednym adresem klienta i limity dla `/api/public/`.
6. **Pierwsza organizacja.** Bez panelu operatora organizację i jej pierwszego administratora zakłada się z wiersza
   poleceń. Administrator dostaje e-mail z linkiem do ustawienia hasła i TOTP, a potem sam zaprasza kolejne osoby:
   ```bash
   docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env run --rm --entrypoint python migrate \
     -m app.accounts create-org --name "Moja Firma S.A." --slug moja-firma --sector other \
     --admin-email admin@example.com --admin-name "Imię Nazwisko"
   ```
   `--sector bank` albo `financial` włącza wymogi DORA i Rekomendacji W.

## Panel operatora (opcjonalnie)

Panel (`admin.html`, API `/platform/*`) służy do zakładania organizacji i administratorów, licencji, eksportu danych
organizacji i redakcji bazy wiedzy. Nie daje dostępu do treści organizacji: łączy się osobną rolą bazy `vaglio_platform`.

1. Cloudflare Access: aplikacja dla adresu panelu z polityką dla Twojego zespołu. Do `deploy/.env` wpisz
   `ACCESS_TEAM_DOMAIN`, `ACCESS_AUD` (tag aplikacji), `PLATFORM_ORIGIN`, `PLATFORM_ALLOWED_DOMAINS` i
   `DB_PLATFORM_PASSWORD` (min. 24 znaki).
2. Start z profilem `panel` (zadanie `migrate` ustawi hasło roli `vaglio_platform`):
   ```bash
   docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env --profile panel up -d --build
   ```
3. Konto operatora (rola `vaglio-admin`, hasło i TOTP ustawia się z linku w e-mailu):
   ```bash
   docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env exec platform-api \
     python -m app.platform_admins add operator@example.com "Imię Nazwisko"
   ```

## Licencje (opcjonalnie)

Domyślnie (`LICENSE_ENFORCEMENT=false`) organizacje nie potrzebują licencji. Po włączeniu licencje nadaje się w panelu,
a po ich końcu dostęp przechodzi przez okres karencji, tryb tylko do odczytu i ograniczenie do zarządzania
organizacją. Przypomnienia wysyła zadanie uruchamiane raz dziennie, np. z crona:

```bash
docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env run --rm -T reminders
```

## Aktualizacja i kopie zapasowe

```bash
git pull
RELEASE=$(git rev-parse --short HEAD) docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env up -d --build
```

Migracje uruchamiają się przy każdym starcie (zadanie `migrate`). Kopia bazy:

```bash
docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env exec -T db \
  pg_dump -U vaglio_owner -Fc vaglio > vaglio-$(date +%F).dump
```

Kopie szyfruj i przechowuj poza serwerem. Kotwice w magazynie WORM pozwalają po odtworzeniu sprawdzić, że dziennik
audytu i rekordy dowodowe nie zostały zmienione (`python -m app.anchor verify` w kontenerze `api`).
