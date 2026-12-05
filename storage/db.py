from __future__ import annotations

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

import config
from storage.models import Base, Company


def make_session_factory(url: str | None = None) -> sessionmaker[Session]:
    engine = create_engine(url or config.DATABASE_URL)
    Base.metadata.create_all(engine)
    return sessionmaker(engine, expire_on_commit=False)


def known_domains(session: Session) -> set[str]:
    return set(session.scalars(select(Company.domain)))
