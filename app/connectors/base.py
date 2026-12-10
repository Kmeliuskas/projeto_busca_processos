from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import hashlib
from typing import Optional

import httpx


DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
}


def make_fingerprint(source: str, external_url: str, title: str = "") -> str:
    """Gera identificador único determinístico para deduplicação de vagas."""
    key = f"{source.strip().lower()}::{(external_url or title).strip().lower()}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]


@dataclass
class RawVacancy:
    source: str
    external_url: str
    title: str
    organization: str = ""
    edital_url: Optional[str] = None
    hint_uf: Optional[str] = None
    hint_city: Optional[str] = None
    ibge_code: Optional[str] = None
    scope_type_hint: Optional[str] = None
    country: str = "BR"
    roles_text: str = ""
    vacancies_count: Optional[int] = None
    vacancies_text: str = ""
    salary_max: Optional[float] = None
    salary_text: str = ""
    education_level: str = "nao_informado"
    registration_deadline: str = ""
    banca: str = ""
    summary: str = ""
    raw_text: str = ""
    published_at: Optional[str] = None
    extra: dict = field(default_factory=dict)

    @property
    def fingerprint(self) -> str:
        return make_fingerprint(self.source, self.external_url, self.title)


class BaseConnector(ABC):
    """Interface base para plugins de fontes de concursos (Brasil ou Global)."""

    id: str = ""
    name: str = ""
    region: str = "Brasil"
    description: str = ""

    @abstractmethod
    async def fetch_vacancies(
        self,
        client: httpx.AsyncClient,
        known_fingerprints: Optional[set[str]] = None,
    ) -> list[RawVacancy]:
        """Coleta vagas abertas da fonte."""
