import logging
import re
import ssl
from typing import Optional

import httpx

from app.connectors.base import BaseConnector, DEFAULT_HEADERS, RawVacancy
from app.services.classifier import (
    normalize_text,
    parse_education_level,
    parse_salary_max,
    parse_vacancies_count,
)

logger = logging.getLogger(__name__)


class QueridoDiarioConnector(BaseConnector):
    id = "querido_diario"
    name = "Querido Diário (Diários Oficiais)"
    region = "Brasil (Prefeituras / Municípios)"
    description = "API oficial do projeto Querido Diário da Open Knowledge Brasil para editais publicados em Diários Oficiais municipais."

    API_URL = "https://queridodiario.ok.org.br/api/gazettes"
    QUERIES = ("concurso publico", "processo seletivo")

    @staticmethod
    def _is_relevant_excerpt(text: str) -> bool:
        norm = normalize_text(text)
        has_opening = any(
            k in norm
            for k in (
                "abertura",
                "inscricoes",
                "edital",
                "provimento de vagas",
                "processo seletivo simplificado",
                "concurso publico",
            )
        )
        has_job_signals = any(
            k in norm
            for k in ("vagas", "cargo", "cargos", "funcao", "funcoes", "vencimento", "salario", "remuneracao")
        )
        return has_opening and has_job_signals

    @classmethod
    def parse_api_payload(cls, data: dict, query_label: str) -> list[RawVacancy]:
        results: list[RawVacancy] = []
        for g in data.get("gazettes", []):
            excerpts = g.get("excerpts") or []
            joined_excerpt = " ".join(excerpts).strip()
            clean_excerpt = re.sub(r"<[^>]+>", " ", joined_excerpt)
            clean_excerpt = re.sub(r"\s+", " ", clean_excerpt).strip()
            if not clean_excerpt or not cls._is_relevant_excerpt(clean_excerpt):
                continue

            city = g.get("territory_name") or ""
            uf = g.get("state_code") or ""
            ibge = str(g.get("territory_id") or "")
            gazette_date = g.get("date") or ""
            pdf_url = g.get("url") or g.get("txt_url") or ""
            if not pdf_url:
                continue

            kind_label = "Concurso Público" if "concurso" in query_label else "Processo Seletivo"
            title = f"Prefeitura de {city} ({uf}) - {kind_label} no Diário Oficial"
            org = f"Prefeitura Municipal de {city}"

            results.append(
                RawVacancy(
                    source=cls.id,
                    external_url=pdf_url,
                    edital_url=pdf_url,
                    title=title,
                    organization=org,
                    hint_uf=uf,
                    hint_city=city,
                    ibge_code=ibge,
                    scope_type_hint="municipal",
                    vacancies_count=parse_vacancies_count(clean_excerpt),
                    salary_max=parse_salary_max(clean_excerpt),
                    education_level=parse_education_level(clean_excerpt),
                    summary=f"Publicado em {gazette_date} no Diário Oficial de {city}/{uf}: {clean_excerpt[:500]}",
                    raw_text=clean_excerpt[:1500],
                    published_at=gazette_date,
                )
            )
        return results

    async def fetch_vacancies(
        self,
        client: httpx.AsyncClient,
        known_fingerprints: Optional[set[str]] = None,
    ) -> list[RawVacancy]:
        ctx = ssl.create_default_context()
        ctx.set_ciphers("DEFAULT:@SECLEVEL=1")

        collected: list[RawVacancy] = []
        seen_urls: set[str] = set()

        async with httpx.AsyncClient(timeout=25.0, follow_redirects=True, verify=ctx) as qd_client:
            for q in self.QUERIES:
                try:
                    resp = await qd_client.get(
                        self.API_URL,
                        params={
                            "querystring": q,
                            "size": 10,
                        },
                        headers={**DEFAULT_HEADERS, "Accept": "application/json"},
                    )
                    if resp.status_code != 200:
                        logger.warning("Querido Diário retornou HTTP %s para %s", resp.status_code, q)
                        continue
                    for vac in self.parse_api_payload(resp.json(), q):
                        if vac.external_url not in seen_urls:
                            seen_urls.add(vac.external_url)
                            collected.append(vac)
                except Exception as exc:
                    logger.warning("Querido Diário falhou para '%s': %s", q, exc)
                    continue

        return collected
