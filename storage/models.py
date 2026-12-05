from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Run(Base):
    __tablename__ = "runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    niche: Mapped[str] = mapped_column(String(200))
    location: Mapped[str] = mapped_column(String(200))
    source: Mapped[str] = mapped_column(String(50))
    verifier: Mapped[str] = mapped_column(String(50), default="")
    limit: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    profile: Mapped[str | None] = mapped_column(String(100), nullable=True)
    found: Mapped[int | None] = mapped_column(Integer, nullable=True)
    processed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    emails_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    usage_json: Mapped[str | None] = mapped_column(Text, nullable=True)  # harcanan istek/kredi
    cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    dry_run: Mapped[bool | None] = mapped_column(Boolean, nullable=True)


class Company(Base):
    __tablename__ = "companies"
    id: Mapped[int] = mapped_column(primary_key=True)
    domain: Mapped[str] = mapped_column(String(255), unique=True, index=True)  # tekrar ayiklama anahtari
    run_id: Mapped[int | None] = mapped_column(ForeignKey("runs.id"), nullable=True)
    name: Mapped[str] = mapped_column(String(300), default="")
    website: Mapped[str] = mapped_column(String(500), default="")
    phone: Mapped[str] = mapped_column(String(100), default="")
    address: Mapped[str] = mapped_column(String(500), default="")
    city: Mapped[str] = mapped_column(String(100), default="")
    state: Mapped[str] = mapped_column(String(50), default="")
    category: Mapped[str] = mapped_column(String(200), default="")
    rating: Mapped[float | None] = mapped_column(Float, nullable=True)
    review_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source: Mapped[str] = mapped_column(String(50), default="")
    source_id: Mapped[str] = mapped_column(String(200), default="")  # OSM id / Places place_id
    crawl_ok: Mapped[bool] = mapped_column(Boolean, default=False)
    is_chain: Mapped[bool | None] = mapped_column(Boolean, default=False, nullable=True)
    chain_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_reasons: Mapped[str | None] = mapped_column(Text, nullable=True)
    top_signal: Mapped[str | None] = mapped_column(String(300), nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    found_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    contacts: Mapped[list["Contact"]] = relationship(back_populates="company", cascade="all, delete-orphan")
    emails: Mapped[list["LeadEmail"]] = relationship(back_populates="company", cascade="all, delete-orphan")
    costs: Mapped[list["CostEvent"]] = relationship(back_populates="company", cascade="all, delete-orphan")
    sources: Mapped[list["CompanySource"]] = relationship(back_populates="company", cascade="all, delete-orphan")
    signals: Mapped[list["Signal"]] = relationship(back_populates="company", cascade="all, delete-orphan")


class Contact(Base):
    __tablename__ = "contacts"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    first_name: Mapped[str] = mapped_column(String(100), default="")
    last_name: Mapped[str] = mapped_column(String(100), default="")
    title: Mapped[str] = mapped_column(String(200), default="")
    icp_fit: Mapped[str] = mapped_column(String(20), default="no")
    reason: Mapped[str] = mapped_column(Text, default="")
    extract_source: Mapped[str] = mapped_column(String(30), default="")
    company: Mapped[Company] = relationship(back_populates="contacts")


class LeadEmail(Base):
    __tablename__ = "emails"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("contacts.id"), nullable=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(20))
    email_source: Mapped[str] = mapped_column(String(20))  # website | pattern
    pattern: Mapped[str] = mapped_column(String(30), default="")
    is_role: Mapped[bool] = mapped_column(Boolean, default=False)
    for_decision_maker: Mapped[bool] = mapped_column(Boolean, default=False)
    detail: Mapped[str] = mapped_column(String(300), default="")
    found_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    company: Mapped[Company] = relationship(back_populates="emails")


class CostEvent(Base):
    __tablename__ = "cost_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id"), nullable=True, index=True)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("runs.id"), nullable=True)
    kind: Mapped[str] = mapped_column(String(30))  # places | llm | verify
    units: Mapped[float] = mapped_column(Float, default=0)
    usd: Mapped[float] = mapped_column(Float, default=0)
    company: Mapped[Company | None] = relationship(back_populates="costs")


class UsageEvent(Base):
    """Harici servis kullanimi (kota sayaci): places istegi, dogrulama kredisi..."""
    __tablename__ = "usage_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    service: Mapped[str] = mapped_column(String(50), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    units: Mapped[int] = mapped_column(Integer, default=1)  # iade icin negatif olabilir
    run_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)


class CompanySource(Base):
    """Bir firmanin hangi kaynaklardan geldigi (domain tek kayit; kaynaklar birlesir)."""
    __tablename__ = "company_sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    source: Mapped[str] = mapped_column(String(50))
    source_id: Mapped[str] = mapped_column(String(200), default="")  # OSM id / place_id
    run_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    company: Mapped[Company] = relationship(back_populates="sources")


class Signal(Base):
    __tablename__ = "signals"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), index=True)
    name: Mapped[str] = mapped_column(String(50))
    weight: Mapped[float] = mapped_column(Float, default=0)
    detail: Mapped[str] = mapped_column(String(300), default="")
    company: Mapped[Company] = relationship(back_populates="signals")


class SiteCache(Base):
    """Taranan sitenin (firmanin kendi icerigi) onbellegi; TTL ile gecerli."""
    __tablename__ = "site_cache"
    domain: Mapped[str] = mapped_column(String(255), primary_key=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    payload: Mapped[str] = mapped_column(Text)


class SearchCache(Base):
    """Kaynak arama sonuclari onbellegi. Places icin yalnizca place_id + website (bkz. DECISIONS)."""
    __tablename__ = "search_cache"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    source: Mapped[str] = mapped_column(String(50))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    payload: Mapped[str] = mapped_column(Text)
