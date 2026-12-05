"""Konfiguracja API ze zmiennych środowiskowych.

Wartości domyślne są bezpieczne dla produkcji (APP_ENV=prod): bez emulatora uwierzytelniania i bez dokumentacji API.
Środowisko lokalne i testowe ustawia APP_ENV=local albo APP_ENV=test jawnie (docker-compose.yml), a dopiero wtedy
działają skróty deweloperskie.
"""
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LOCAL_DB = "postgresql+psycopg://vaglio_app:vaglio_app_local@localhost:5440/vaglio"
LOCAL_DB_OWNER = "postgresql+psycopg://vaglio_owner:vaglio_owner_local@localhost:5440/vaglio"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    app_env: Literal["local", "test", "prod"] = "prod"

    # Rola aplikacji (bez BYPASSRLS). Rola właściciela tabel służy tylko migracjom i kotwicom:
    # entrypoint.sh usuwa ją ze środowiska procesu API przed startem serwera.
    database_url: str = LOCAL_DB
    database_url_owner: str | None = None

    firebase_project_id: str = "demo-vaglio"
    firebase_auth_emulator_host: str | None = None

    # Źródła dopuszczone przez CORS, po przecinku. Domyślnie żadne: front działa pod tym samym adresem co API
    # (nginx w produkcji, proxy Vite lokalnie). Ustaw tylko wtedy, gdy front jest pod innym adresem.
    cors_origins: str = ""

    # Eksport danych organizacji (app/export.py): rezerwa wolnego miejsca na dysku i opcjonalny pułap pliku (0 = brak)
    export_disk_reserve_bytes: int = 2 * 1024**3
    export_max_bytes: int = 0

    # Kotwice łańcuchów audytu i dowodów poza bazą (app/anchor.py). Lokalnie katalog i klucz HMAC
    # z kodu; w produkcji bucket S3 z Object Lock COMPLIANCE (s3://bucket/prefiks) i klucz HMAC w KMS.
    anchor_sink: str = "dir:/var/lib/vaglio/anchors"
    anchor_hmac_key: str | None = None
    anchor_kms_key_id: str | None = None
    anchor_retention_days: int = 3650
    # Magazyn zgodny z S3 poza AWS (Cloudflare R2): adres API i sposób blokady.
    #   object_lock  retencja COMPLIANCE ustawiana przy każdym zapisie (AWS S3)
    #   bucket       retencję trzyma reguła blokady bucketu (R2 bucket lock); zapis bez nagłówków Object Lock
    anchor_s3_endpoint: str | None = None
    anchor_lock: Literal["object_lock", "bucket"] = "object_lock"

    # Adres, pod którym działa aplikacja (linki w zaproszeniach i resetach hasła). W produkcji wymagany jawnie.
    app_url: str = "http://localhost:5173"
    # Drugi składnik (TOTP) wymagany w tokenie Firebase. W produkcji zawsze; lokalnie emulator go nie obsługuje.
    mfa_required: bool = False
    # Licencje organizacji (app/license.py) i przypomnienia o nich (app/reminders.py). Usługa VAGLIO
    # (app.vaglio.one) ustawia LICENSE_ENFORCEMENT=true; własna instalacja domyślnie działa bez licencji.
    license_enforcement: bool = False
    # Akceptacja Regulaminu i Umowy powierzenia usługi VAGLIO (app/legal.py). Tylko w usłudze VAGLIO
    # (LEGAL_ENFORCEMENT=true); własna instalacja nie przyjmuje warunków operatora usługi.
    legal_enforcement: bool = False
    # Proces panelu zespołu (platform-api, reminders): bez kotwic i bez sekretów R2/HMAC w środowisku
    platform_only: bool = False

    # Panel operatora (osobny proces: entrypoint.sh platform). Dostęp przez
    # Cloudflare Access: każde żądanie niesie JWT w Cf-Access-Jwt-Assertion, weryfikowany kluczami zespołu Access
    # (https://<zespół>.cloudflareaccess.com) i tagiem aud aplikacji.
    platform_database_url: str | None = None
    access_team_domain: str = ""
    access_aud: str | None = None
    # Druga kontrola po polityce Access: domeny i pojedyncze adresy (rozdzielone przecinkami)
    platform_allowed_domains: str = ""
    platform_allowed_emails: str = ""
    platform_origin: str = "http://localhost:5173"

    # Sentry. Bez DSN nic nie jest wysyłane.
    sentry_dsn: str | None = None
    sentry_environment: str = "production"
    release: str | None = None
    sentry_traces_sample_rate: float = 0.1

    # E-mail przez Resend (app/mail.py). Bez klucza wiadomości są tylko logowane (lokalnie i w testach).
    resend_api_key: str | None = None
    mail_from: str = "VAGLIO <noreply@example.com>"
    # Adres do odpowiedzi i kontaktu w treści wiadomości (puste: bez Reply-To i bez zdania o kontakcie)
    mail_reply_to: str = ""
    # Skrzynka zespołu operatora (kopie przypomnień o licencjach); puste: bez kopii
    mail_team_to: str | None = None
    # Dane operatora w stopce wiadomości (np. nazwa firmy, adres, KRS); puste: bez tej linii
    mail_operator: str = ""
    # Strona operatora (stopka wiadomości, polityka prywatności pod /polityka-prywatnosci i /en/privacy-policy);
    # puste: stopka wskazuje adres aplikacji i nie ma linku do polityki
    site_url: str = ""
    # Termin pełnego stosowania AI Act dla systemów wysokiego ryzyka
    ai_act_deadline: str = "2027-12-02"

    @property
    def is_dev(self) -> bool:
        return self.app_env in ("local", "test")

    @property
    def require_mfa(self) -> bool:
        return self.app_env == "prod" or self.mfa_required

    @property
    def enforce_license(self) -> bool:
        return self.license_enforcement

    @property
    def enforce_legal(self) -> bool:
        return self.legal_enforcement

    def owner_url(self) -> str:
        """Adres roli właściciela tabel: tylko dla migracji i zadań administracyjnych, nigdy dla obsługi żądań."""
        if self.database_url_owner:
            return self.database_url_owner
        if self.is_dev:
            return LOCAL_DB_OWNER
        raise RuntimeError("DATABASE_URL_OWNER jest wymagany do migracji")

    @model_validator(mode="after")
    def _prod_guard(self) -> "Settings":
        """Konfiguracja deweloperska nie może wystartować jako produkcyjna."""
        if self.is_dev:
            return self
        problems = []
        if self.firebase_auth_emulator_host:
            problems.append("FIREBASE_AUTH_EMULATOR_HOST (emulator nie sprawdza podpisu tokenu)")
        if self.firebase_project_id.startswith("demo-"):
            problems.append("FIREBASE_PROJECT_ID=demo-* (projekt demonstracyjny)")
        if "database_url" not in self.model_fields_set or "_local@" in self.database_url:
            problems.append("DATABASE_URL (wymagany jawnie, bez lokalnego hasła)")
        if self.platform_only:
            if not self.platform_database_url:
                problems.append("PLATFORM_DATABASE_URL (wymagany dla PLATFORM_ONLY)")
        elif "app_url" not in self.model_fields_set and "localhost" in self.app_url:
            problems.append("APP_URL (publiczny adres aplikacji, linki w zaproszeniach)")
        elif not self.anchor_sink.startswith("s3://"):
            problems.append("ANCHOR_SINK (wymagany s3://bucket/prefiks z blokadą usuwania)")
        # Podpis kotwic: klucz w AWS KMS albo, przy R2 z blokadą bucketu, klucz HMAC w sekrecie serwera.
        # Drugi wariant to kompromis opisany w docs/DEVELOPMENT.md: klucz jest w pamięci procesu API.
        r2_hmac = (self.anchor_lock == "bucket" and self.anchor_s3_endpoint
                   and self.anchor_hmac_key and len(self.anchor_hmac_key) >= 32)
        if not self.platform_only and not (self.anchor_kms_key_id or r2_hmac):
            problems.append("ANCHOR_KMS_KEY_ID albo ANCHOR_LOCK=bucket z ANCHOR_S3_ENDPOINT i ANCHOR_HMAC_KEY (min. 32 znaki)")
        if problems:
            raise ValueError("APP_ENV=prod, a konfiguracja jest deweloperska: " + "; ".join(problems))
        return self


settings = Settings()
