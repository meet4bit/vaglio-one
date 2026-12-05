#!/bin/sh
# Uruchamia całe środowisko VAGLIO w Dockerze: pusta aplikacja, konta w emulatorze Firebase Auth.
#
# Dysk w formacie exFAT dostaje od macOS pliki metadanych "._*", których Docker nie potrafi
# odczytać przy budowaniu obrazów. Skrypt usuwa je przed każdym startem.
#
# Użycie:
#   ./start.sh                              budowa i start w tle
#   ./start.sh admin <e-mail> [organizacja] [sektor]
#                                           pierwsza organizacja i jej administrator (sektor: bank, financial,
#                                           other; domyślnie other); link do ustawienia hasła pojawia się w wyniku
#   ./start.sh logs                         start i podgląd logów
#   ./start.sh stop                         zatrzymanie (dane zostają)
#   ./start.sh reset                        zatrzymanie i usunięcie danych (baza i konta od zera)
#   ./start.sh migrate                      migracje bazy i kotwice łańcuchów (startuje też samo przed API)
#   ./start.sh prod                         podgląd wersji produkcyjnej frontu (build i nginx)
#
# Testy, dane przykładowe i wersja demo są w osobnym repozytorium meet4bit/vaglio-demo.
set -e
cd "$(dirname "$0")"
find . -name '._*' -not -path '*/node_modules/*' -delete 2>/dev/null || true

case "${1:-up}" in
  up)
    docker compose up -d --build
    echo ""
    echo "VAGLIO:             http://localhost:${WEB_PORT:-5173}"
    echo "API (dokumentacja): http://localhost:${API_PORT:-8001}/docs"
    echo "Konta (emulator):   http://localhost:4000/auth"
    orgs=$(docker compose exec -T db psql -U vaglio_owner -d vaglio -tAc "SELECT count(*) FROM tenant" 2>/dev/null || echo "?")
    if [ "$orgs" = "0" ]; then
      echo ""
      echo "Baza jest pusta. Pierwszy administrator: ./start.sh admin <e-mail> [organizacja]"
    fi
    ;;
  admin)
    EMAIL=${2:?"Użycie: ./start.sh admin <e-mail> [organizacja] [sektor]"}
    ORG=${3:-Moja organizacja}
    SECTOR=${4:-other}
    NAME=$(printf '%s' "$EMAIL" | cut -d@ -f1)
    docker compose up -d --build db auth api
    # Adres organizacji z nazwy: małe litery bez polskich znaków, cyfry i myślniki (Python w obrazie API)
    SLUG=$(docker compose run --rm --no-deps -T --entrypoint python migrate -c '
import re, sys, unicodedata
s = sys.argv[1].lower().replace("ł", "l")
s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:80]
print(s if len(s) >= 3 else "organizacja")' "$ORG" 2>/dev/null)
    # Zadanie z poświadczeniami właściciela tabel (organizację zakłada rola właściciela, nie rola aplikacji).
    # Lokalnie bez RESEND_API_KEY zaproszenie nie wychodzi, a jego treść z linkiem trafia do wyniku.
    docker compose run --rm --no-deps --entrypoint python migrate -m app.accounts create-org \
      --name "$ORG" --slug "$SLUG" --sector "$SECTOR" --admin-email "$EMAIL" --admin-name "$NAME"
    echo ""
    echo "Otwórz link z wiadomości powyżej, ustaw hasło i zaloguj się: http://localhost:${WEB_PORT:-5173}"
    ;;
  logs)
    docker compose up -d --build
    docker compose logs -f
    ;;
  stop)
    docker compose stop
    ;;
  reset)
    docker compose down -v
    echo "Dane usunięte. Uruchom ./start.sh i ./start.sh admin, żeby zacząć od pustej aplikacji."
    ;;
  migrate)
    docker compose run --rm --build migrate
    ;;
  prod)
    docker compose up -d db auth api
    docker compose --profile prod up -d --build web-prod
    echo ""
    echo "VAGLIO (produkcyjny build frontu): http://localhost:${PROD_PORT:-8088}"
    ;;
  *)
    echo "Nieznana komenda: $1"; exit 1
    ;;
esac
