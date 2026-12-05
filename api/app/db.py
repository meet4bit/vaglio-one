"""Połączenie z bazą i izolacja dzierżawców.

Każda transakcja sesji aplikacji ustawia `app.tenant_id` (SET LOCAL przez set_config),
a polityki Row-Level Security w PostgreSQL filtrują wiersze po `tenant_id`.
Identyfikator dzierżawcy pochodzi wyłącznie z tokenu (claim `tid`), nigdy z żądania.
"""
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def owner_session() -> Session:
    """Sesja właściciela tabel (omija RLS). Wyłącznie dla zadań administracyjnych uruchamianych poza API
    (kotwice, role bazy, zakładanie organizacji); proces obsługujący żądania nie ma tych poświadczeń w środowisku."""
    owner_engine = create_engine(settings.owner_url(), pool_pre_ping=True)
    return Session(bind=owner_engine, autoflush=False, expire_on_commit=False)


@event.listens_for(Session, "after_begin")
def _apply_tenant(session: Session, transaction, connection) -> None:
    session.info.pop("today", None)  # app/routers/common.py: today() liczy datę na nowo w każdej transakcji
    tenant_id = session.info.get("tenant_id")
    if tenant_id:
        connection.execute(
            text("SELECT set_config('app.tenant_id', :tid, true)"), {"tid": str(tenant_id)}
        )
        # Strefa czasowa organizacji (ustawiona przy onboardingu): CURRENT_DATE, terminy i „dzisiaj” w API liczone
        # są według niej, a nie według zegara serwera (UTC). Odczyt organizacji przechodzi już przez RLS.
        connection.execute(text(
            "SELECT set_config('TimeZone', COALESCE((SELECT time_zone FROM tenant WHERE id = :tid), 'UTC'), true)"
        ), {"tid": str(tenant_id)})


def tenant_session(tenant_id) -> Session:
    session = SessionLocal()
    session.info["tenant_id"] = str(tenant_id)
    return session
