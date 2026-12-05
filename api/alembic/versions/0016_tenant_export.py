"""Eksport danych organizacji z panelu zespołu VAGLIO (docs/EXPORT.md).

Rola panelu vaglio_platform nadal NIE dostaje uprawnień do tabel z treściami klientów. Jedyna droga do treści
to trzy funkcje SECURITY DEFINER (właściciel tabel omija RLS), które wymuszają ślad przed odczytem:

    platform_export_begin(tenant, osoba, format)   zakłada bilet eksportu (data_export) i w tej samej transakcji
                                                   dopisuje zdarzenie platform.data_export do łańcucha dziennika
                                                   audytu klienta; zwraca identyfikator biletu
    platform_export_open(bilet)                    otwiera bilet w transakcji odczytu (REPEATABLE READ: jedna
                                                   spójna migawka wszystkich tabel); bilet otwiera się raz, tylko
                                                   w transakcji późniejszej niż ta, która go założyła (ślad jest już
                                                   zatwierdzony i nie zniknie przy wycofaniu), i najwyżej 10 minut
                                                   od założenia
    platform_export_rows(bilet, tabela)            wiersze jednej tabeli z białej listy jako JSON, tylko dla
                                                   organizacji z biletu i tylko w transakcji, która bilet otworzyła

Tabele data_export i data_export_use są tylko do dopisywania; panel czyta data_export (historia eksportów),
a pisze wyłącznie przez funkcje. Zdarzenie w dzienniku klienta ma ten sam format i łańcuch SHA-256 co app/ledger.py.

Revision ID: 0016
"""
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None

# Biała lista tabel: ta sama co app/export.py (EXPORT_TABLES). Tabela → kolumny pomijane.
TABLES = {
    "tenant": [], "principal": ["idp_subject"], "legal_acceptance": [], "vendor": [], "contract": [], "ai_system": [],
    "system_relation": [], "business_process": [], "process_link": [], "risk": [], "validation": [],
    "plan_metric": [], "run": [], "metric_result": [], "signature": [], "finding": [], "evidence_record": [],
    "policy_exception": [], "exception_decision": [], "monitor": [], "monitor_sample": [],
    "integration_key": ["key_hash"], "incident": [], "incident_classification": [], "ai_bom_version": [],
    "system_change": [], "change_gate": [], "change_approval": [], "audit_event": [],
}


def _case() -> str:
    """CASE p_table WHEN ... THEN zapytanie: nazwy tabel i kolumn są stałymi z migracji, nie z parametru."""
    whens = []
    for table, omit in TABLES.items():
        drop = "".join(f" - '{c}'" for c in omit)
        where = "t.id = $1" if table == "tenant" else "t.tenant_id = $1"
        order = "t.seq" if table == "evidence_record" else "t.id"
        whens.append(f"WHEN '{table}' THEN 'SELECT to_jsonb(t){drop.replace(chr(39), chr(39) * 2)} FROM public.{table} t "
                     f"WHERE {where} ORDER BY {order}'")
    return "CASE p_table " + " ".join(whens) + " END"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS data_export (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant(id),
            requested_by varchar(200) NOT NULL,
            format varchar(8) NOT NULL CONSTRAINT ck_data_export_format CHECK (format IN ('json', 'csv')),
            requested_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_data_export_tenant_id ON data_export (tenant_id, requested_at)")
    # Otwarcie biletu: jeden wiersz na bilet (klucz główny), z numerem transakcji, która czyta dane
    op.execute("""
        CREATE TABLE IF NOT EXISTS data_export_use (
            export_id uuid PRIMARY KEY REFERENCES data_export(id),
            opened_at timestamptz NOT NULL DEFAULT now(),
            txid bigint NOT NULL
        )
    """)
    op.execute("ALTER TABLE data_export ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE data_export_use ENABLE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS platform_all ON data_export")
    op.execute("CREATE POLICY platform_all ON data_export TO vaglio_platform USING (true)")
    op.execute("GRANT SELECT ON data_export TO vaglio_platform")
    for table in ("data_export", "data_export_use"):
        op.execute(f"DROP TRIGGER IF EXISTS {table}_append_only ON {table}")
        op.execute(f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION forbid_change()")
    # Wersja schematu w metadanych eksportu
    op.execute("GRANT SELECT ON alembic_version TO vaglio_platform")

    # Bilet eksportu i zdarzenie w łańcuchu dziennika audytu klienta (format jak app/ledger.py:audit).
    # at w formacie Pythona datetime.isoformat() w UTC: bez części ułamkowej, gdy mikrosekundy = 0.
    # Blokada doradcza chroni łańcuch tylko w READ COMMITTED (w innym poziomie migawka mogła powstać przed nią).
    op.execute("""
        CREATE OR REPLACE FUNCTION platform_export_begin(p_tenant uuid, p_actor text, p_format text)
        RETURNS uuid
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER
        SET search_path = pg_catalog, public, pg_temp
        SET lock_timeout = '10s'
        AS $$
        DECLARE
            v_id uuid := gen_random_uuid();
            v_at timestamptz;
            v_utc timestamp;
            v_at_txt text;
            v_body text;
            v_prev text;
        BEGIN
            IF current_setting('transaction_isolation') <> 'read committed' THEN
                RAISE EXCEPTION 'export_isolation_read_committed_required' USING ERRCODE = '25001';
            END IF;
            IF NOT EXISTS (SELECT 1 FROM public.tenant WHERE id = p_tenant) THEN
                RAISE EXCEPTION 'export_tenant_not_found' USING ERRCODE = 'P0002';
            END IF;
            IF p_format NOT IN ('json', 'csv') OR coalesce(length(p_actor), 0) NOT BETWEEN 3 AND 200 THEN
                RAISE EXCEPTION 'export_invalid' USING ERRCODE = '22023';
            END IF;
            INSERT INTO public.data_export (id, tenant_id, requested_by, format, requested_at)
                VALUES (v_id, p_tenant, p_actor, p_format, now());

            -- Ta sama blokada co app/ledger.py:_lock (klucz z uuid::text, małe litery jak str(uuid) w Pythonie)
            PERFORM pg_advisory_xact_lock(hashtext('audit:' || p_tenant::text));
            -- Czas zdarzenia po blokadzie, jak w ledger.audit (datetime.now po _lock)
            v_at := clock_timestamp();
            v_utc := v_at AT TIME ZONE 'UTC';
            v_at_txt := to_char(v_utc, 'YYYY-MM-DD"T"HH24:MI:SS')
                || CASE WHEN to_char(v_utc, 'US') = '000000' THEN '' ELSE '.' || to_char(v_utc, 'US') END
                || '+00:00';
            -- JSON kanoniczny (klucze posortowane, bez spacji) jak app/ledger.py:canonical
            -- (null jako osobny literał: w op.execute zapis dwukropek+null byłby parametrem SQLAlchemy)
            v_body := '{"action":"platform.data_export","actor_id":' || 'null' || ',"at":' || to_json(v_at_txt)::text
                || ',"decision":"allow","details":{"actor":' || to_json(p_actor)::text
                || ',"export_id":' || to_json(v_id::text)::text
                || ',"format":' || to_json(p_format)::text
                || '},"object_id":' || to_json(v_id::text)::text
                || ',"object_type":"data_export","tenant_id":' || to_json(p_tenant::text)::text || '}';
            SELECT hash INTO v_prev FROM public.audit_event WHERE tenant_id = p_tenant ORDER BY id DESC LIMIT 1;
            v_prev := coalesce(v_prev, repeat('0', 64));
            INSERT INTO public.audit_event (tenant_id, at, actor_id, action, object_type, object_id, decision, details,
                                            prev_hash, hash)
            VALUES (p_tenant, v_at, NULL, 'platform.data_export', 'data_export', v_id::text, 'allow',
                    jsonb_build_object('actor', p_actor, 'export_id', v_id::text, 'format', p_format),
                    v_prev, encode(sha256(convert_to(v_prev || v_body, 'UTF8')), 'hex'));
            RETURN v_id;
        END
        $$;
    """)

    op.execute("""
        CREATE OR REPLACE FUNCTION platform_export_open(p_export uuid)
        RETURNS void
        LANGUAGE plpgsql VOLATILE SECURITY DEFINER
        SET search_path = pg_catalog, public, pg_temp
        AS $$
        DECLARE
            e public.data_export;
        BEGIN
            SELECT * INTO e FROM public.data_export WHERE id = p_export;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'export_ticket_not_found' USING ERRCODE = 'P0002';
            END IF;
            -- Ślad (bilet i zdarzenie w dzienniku klienta) musi być zatwierdzony w osobnej, wcześniejszej transakcji
            IF e.requested_at >= now() THEN
                RAISE EXCEPTION 'export_ticket_not_committed' USING ERRCODE = '55000';
            END IF;
            IF e.requested_at < now() - interval '10 minutes' THEN
                RAISE EXCEPTION 'export_ticket_expired' USING ERRCODE = '55000';
            END IF;
            -- Jedna migawka dla wszystkich tabel eksportu
            IF current_setting('transaction_isolation') <> 'repeatable read' THEN
                RAISE EXCEPTION 'export_isolation_repeatable_read_required' USING ERRCODE = '25001';
            END IF;
            BEGIN
                INSERT INTO public.data_export_use (export_id, txid) VALUES (p_export, txid_current());
            EXCEPTION WHEN unique_violation THEN
                RAISE EXCEPTION 'export_ticket_used' USING ERRCODE = '55000';
            END;
        END
        $$;
    """)

    op.execute(f"""
        CREATE OR REPLACE FUNCTION platform_export_rows(p_export uuid, p_table text)
        RETURNS SETOF jsonb
        LANGUAGE plpgsql STABLE SECURITY DEFINER
        SET search_path = pg_catalog, public, pg_temp
        SET TimeZone = 'UTC'
        AS $$
        DECLARE
            e public.data_export;
            v_sql text;
        BEGIN
            SELECT * INTO e FROM public.data_export WHERE id = p_export;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'export_ticket_not_found' USING ERRCODE = 'P0002';
            END IF;
            IF e.requested_at >= now() THEN
                RAISE EXCEPTION 'export_ticket_not_committed' USING ERRCODE = '55000';
            END IF;
            -- Tylko transakcja, która otworzyła bilet (platform_export_open)
            IF NOT EXISTS (SELECT 1 FROM public.data_export_use u
                           WHERE u.export_id = p_export AND u.txid = txid_current_if_assigned()) THEN
                RAISE EXCEPTION 'export_ticket_not_opened' USING ERRCODE = '55000';
            END IF;
            v_sql := {_case()};
            IF v_sql IS NULL THEN
                RAISE EXCEPTION 'export_table_not_allowed' USING ERRCODE = '42501';
            END IF;
            -- RETURN QUERY zbiera wynik tabeli po stronie serwera przed zwrotem (przy obecnych rozmiarach
            -- organizacji akceptowalne; docs/EXPORT.md, rozdz. 5)
            RETURN QUERY EXECUTE v_sql USING e.tenant_id;
        END
        $$;
    """)
    for fn in ("platform_export_begin(uuid, text, text)", "platform_export_open(uuid)", "platform_export_rows(uuid, text)"):
        op.execute(f"REVOKE ALL ON FUNCTION {fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {fn} TO vaglio_platform")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS platform_export_rows(uuid, text)")
    op.execute("DROP FUNCTION IF EXISTS platform_export_open(uuid)")
    op.execute("DROP FUNCTION IF EXISTS platform_export_begin(uuid, text, text)")
    op.execute("REVOKE SELECT ON alembic_version FROM vaglio_platform")
    op.execute("DROP TABLE IF EXISTS data_export_use")
    op.execute("DROP TABLE IF EXISTS data_export")
