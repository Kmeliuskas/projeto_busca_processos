from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


VacancyStatus = Literal["new", "favorite", "applied", "ignored"]
ScopeMode = Literal["radius", "states", "global"]


class VacancyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    fingerprint: str
    source: str
    external_url: str
    edital_url: Optional[str] = None
    title: str
    organization: str
    category: str
    scope_type: str
    country: str
    state_uf: Optional[str] = None
    city: Optional[str] = None
    ibge_code: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    roles_text: str
    vacancies_count: Optional[int] = None
    vacancies_text: str
    salary_max: Optional[float] = None
    salary_text: str
    education_level: str
    registration_deadline: str
    banca: str
    summary: str
    status: str
    published_at: Optional[str] = None
    first_seen_at: datetime
    updated_at: datetime
    distance_km: Optional[float] = None
    matched_radars: list[str] = Field(default_factory=list)


class VacancyListResponse(BaseModel):
    items: list[VacancyOut]
    total: int
    page: int
    page_size: int


class VacancyStatusPatch(BaseModel):
    status: VacancyStatus


class RadarBase(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    active: bool = True
    keywords: list[str] = Field(default_factory=list)
    categories: list[str] = Field(default_factory=list)
    education_levels: list[str] = Field(default_factory=list)
    min_salary: Optional[float] = Field(default=None, ge=0)
    scope_mode: ScopeMode = "radius"
    center_label: str = ""
    center_lat: Optional[float] = None
    center_lon: Optional[float] = None
    center_uf: Optional[str] = None
    radius_km: float = Field(default=50.0, ge=1.0, le=5000.0)
    include_national_state: bool = True
    target_states: list[str] = Field(default_factory=list)


class RadarCreate(RadarBase):
    pass


class RadarUpdate(RadarBase):
    pass


class RadarOut(RadarBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    baseline_completed: bool
    created_at: datetime
    updated_at: datetime
    match_count: int = 0


class AlertOut(BaseModel):
    id: int
    radar_id: int
    radar_name: str
    vacancy_id: int
    vacancy_title: str
    vacancy_organization: str
    vacancy_category: str
    vacancy_city: Optional[str] = None
    vacancy_uf: Optional[str] = None
    vacancy_salary_text: str = ""
    vacancy_url: str
    message: str
    distance_km: Optional[float] = None
    telegram_sent: bool
    is_baseline: bool
    created_at: datetime


class GeoPlaceOut(BaseModel):
    label: str
    city: str
    uf: Optional[str] = None
    country: str = "BR"
    ibge: Optional[str] = None
    lat: float
    lon: float


class SettingsOut(BaseModel):
    telegram_bot_token_masked: str
    telegram_configured: bool
    telegram_chat_id: str
    scan_interval_minutes: int
    sound_enabled: bool
    browser_notifications_enabled: bool
    enable_pci: bool
    enable_concursos_brasil: bool
    enable_querido_diario: bool


class SettingsUpdate(BaseModel):
    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    scan_interval_minutes: Optional[int] = Field(default=None, ge=1, le=1440)
    sound_enabled: Optional[bool] = None
    browser_notifications_enabled: Optional[bool] = None
    enable_pci: Optional[bool] = None
    enable_concursos_brasil: Optional[bool] = None
    enable_querido_diario: Optional[bool] = None


class TelegramTestRequest(BaseModel):
    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None


class ConnectorStatusOut(BaseModel):
    id: str
    name: str
    region: str
    description: str
    enabled: bool


class ScanRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    started_at: datetime
    finished_at: Optional[datetime] = None
    status: str
    sources_checked: list[str]
    vacancies_found: int
    new_vacancies: int
    alerts_triggered: int
    error_message: str


class MonitorStatusOut(BaseModel):
    is_scanning: bool
    total_vacancies: int
    active_radars: int
    total_alerts: int
    scan_interval_minutes: int
    next_scan_at: Optional[datetime] = None
    telegram_running: bool
    telegram_bot_username: Optional[str] = None
    connectors: list[ConnectorStatusOut]
    recent_scans: list[ScanRunOut]
