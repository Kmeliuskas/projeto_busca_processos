from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Vacancy(Base):
    """Vaga de concurso ou processo seletivo público coletada pelas fontes."""

    __tablename__ = "vacancies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    fingerprint: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    source: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    external_url: Mapped[str] = mapped_column(String(1024), nullable=False)
    edital_url: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)

    title: Mapped[str] = mapped_column(String(512), nullable=False)
    organization: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    category: Mapped[str] = mapped_column(String(64), index=True, nullable=False, default="Órgão Público")
    scope_type: Mapped[str] = mapped_column(
        String(32), index=True, nullable=False, default="municipal"
    )  # municipal, state, national, international

    country: Mapped[str] = mapped_column(String(8), index=True, nullable=False, default="BR")
    state_uf: Mapped[Optional[str]] = mapped_column(String(8), index=True, nullable=True)
    city: Mapped[Optional[str]] = mapped_column(String(128), index=True, nullable=True)
    ibge_code: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    latitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    longitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    roles_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    vacancies_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    vacancies_text: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    salary_max: Mapped[Optional[float]] = mapped_column(Float, index=True, nullable=True)
    salary_text: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    education_level: Mapped[str] = mapped_column(
        String(32), index=True, nullable=False, default="nao_informado"
    )  # fundamental, medio, tecnico, superior, todos, nao_informado
    registration_deadline: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    banca: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    raw_text: Mapped[str] = mapped_column(Text, nullable=False, default="")

    status: Mapped[str] = mapped_column(
        String(24), index=True, nullable=False, default="new"
    )  # new, favorite, applied, ignored

    published_at: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    alerts: Mapped[list["AlertLog"]] = relationship(
        "AlertLog", back_populates="vacancy", cascade="all, delete-orphan"
    )


class Radar(Base):
    """Perfil de monitoramento automático ('Radar') configurado pelo usuário."""

    __tablename__ = "radars"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True, nullable=False)

    keywords: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    categories: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    education_levels: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    min_salary: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    scope_mode: Mapped[str] = mapped_column(
        String(24), default="radius", nullable=False
    )  # radius, states, global
    center_label: Mapped[str] = mapped_column(String(160), default="", nullable=False)
    center_lat: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    center_lon: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    center_uf: Mapped[Optional[str]] = mapped_column(String(8), nullable=True)
    radius_km: Mapped[float] = mapped_column(Float, default=50.0, nullable=False)
    include_national_state: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    target_states: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)

    baseline_completed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)

    alerts: Mapped[list["AlertLog"]] = relationship(
        "AlertLog", back_populates="radar", cascade="all, delete-orphan"
    )


class AlertLog(Base):
    """Registro de alertas disparados quando uma vaga dá match com um Radar."""

    __tablename__ = "alert_logs"
    __table_args__ = (UniqueConstraint("radar_id", "vacancy_id", name="uq_radar_vacancy"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    radar_id: Mapped[int] = mapped_column(ForeignKey("radars.id", ondelete="CASCADE"), index=True)
    vacancy_id: Mapped[int] = mapped_column(ForeignKey("vacancies.id", ondelete="CASCADE"), index=True)

    message: Mapped[str] = mapped_column(String(512), nullable=False)
    distance_km: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    telegram_sent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_baseline: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)

    radar: Mapped["Radar"] = relationship("Radar", back_populates="alerts")
    vacancy: Mapped["Vacancy"] = relationship("Vacancy", back_populates="alerts")


class AppSetting(Base):
    """Configurações dinâmicas editáveis pelo painel web."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class ScanRun(Base):
    """Histórico de execuções de varredura dos conectores."""

    __tablename__ = "scan_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="running", nullable=False)
    sources_checked: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    vacancies_found: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    new_vacancies: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    alerts_triggered: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_message: Mapped[str] = mapped_column(Text, default="", nullable=False)
