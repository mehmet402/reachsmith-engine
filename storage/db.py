from __future__ import annotations

from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

import config
from storage.models import Base, Company


def ensure_columns(engine: Engine) -> None:
    """Hafif gocu: create_all mevcut tablolara yeni sutun eklemez; eksik sutunlari ALTER ile ekle."""
    insp = inspect(engine)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name not in have:
                    ddl = col.type.compile(dialect=engine.dialect)
                    conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {ddl}'))


def make_session_factory(url: str | None = None) -> sessionmaker[Session]:
    engine = create_engine(url or config.DATABASE_URL)
    Base.metadata.create_all(engine)
    ensure_columns(engine)
    return sessionmaker(engine, expire_on_commit=False)


def known_domains(session: Session) -> set[str]:
    return set(session.scalars(select(Company.domain)))
