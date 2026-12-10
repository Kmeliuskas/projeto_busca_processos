import asyncio
import re
from typing import Optional

from bs4 import BeautifulSoup
import httpx

from app.connectors.base import BaseConnector, DEFAULT_HEADERS, RawVacancy, make_fingerprint
from app.services.classifier import (
    parse_education_level,
    parse_salary_max,
    parse_vacancies_count,
)
from app.services.geo import UF_SET


class PCIConcursosConnector(BaseConnector):
    id = "pci_concursos"
    name = "PCI Concursos"
    region = "Brasil (Nacional, Estaduais e Prefeituras)"
    description = "Maior portal brasileiro de concursos abertos em prefeituras, bancos, tribunais e órgãos federais."

    LIST_URL = "https://www.pciconcursos.com.br/concursos/"
    MAX_LIST_ITEMS = 120
    MAX_DETAIL_ENRICH = 15

    @classmethod
    def parse_listing_html(cls, html: bytes | str) -> list[RawVacancy]:
        soup = BeautifulSoup(html, "lxml")
        results: list[RawVacancy] = []
        seen_urls: set[str] = set()

        for ca in soup.select("div.ca"):
            a = ca.find("a", href=True)
            if not a:
                continue
            href = a["href"].strip()
            if not href or href in seen_urls:
                continue
            seen_urls.add(href)

            org_title = a.get_text(" ", strip=True)
            parent = ca.parent
            cc = parent.find("div", class_="cc") if parent else None
            cd = parent.find("div", class_="cd") if parent else None
            ce = parent.find("div", class_="ce") if parent else None

            uf_raw = cc.get_text(" ", strip=True).upper() if cc else ""
            hint_uf = uf_raw if uf_raw in UF_SET else None

            cd_raw = cd.get_text(" | ", strip=True) if cd else ""
            ce_raw = ce.get_text(" ", strip=True).replace("|", " ").strip() if ce else ""
            ce_raw = re.sub(r"\s+", " ", ce_raw)

            parts = [p.strip() for p in cd_raw.split("|") if p.strip()]
            vagas_sal_part = parts[0] if parts else cd_raw
            roles_part = parts[1] if len(parts) >= 2 else ""
            edu_part = parts[-1] if len(parts) >= 2 else cd_raw

            vacancies_count = parse_vacancies_count(vagas_sal_part)
            salary_max = parse_salary_max(vagas_sal_part)
            salary_match = re.search(r"(?:até\s*)?R\$\s*[\d.,]+(?:\s*mil)?", vagas_sal_part, re.IGNORECASE)
            salary_text = salary_match.group(0).strip() if salary_match else ""
            vac_match = re.search(r"\d[\d.]*\s*vagas?", vagas_sal_part, re.IGNORECASE)
            vacancies_text = vac_match.group(0).strip() if vac_match else ""
            edu_level = parse_education_level(edu_part)

            summary_bits = [bit for bit in [cd_raw, f"Inscrições: {ce_raw}" if ce_raw else ""] if bit]
            results.append(
                RawVacancy(
                    source=cls.id,
                    external_url=href,
                    title=org_title,
                    organization=org_title,
                    hint_uf=hint_uf,
                    scope_type_hint="national" if hint_uf is None else None,
                    roles_text=roles_part,
                    vacancies_count=vacancies_count,
                    vacancies_text=vacancies_text,
                    salary_max=salary_max,
                    salary_text=salary_text,
                    education_level=edu_level,
                    registration_deadline=ce_raw,
                    summary=" • ".join(summary_bits),
                    raw_text=f"{org_title} {uf_raw} {cd_raw} {ce_raw}",
                )
            )
            if len(results) >= cls.MAX_LIST_ITEMS:
                break

        return results

    @staticmethod
    def parse_detail_html(html: bytes | str, base_vacancy: RawVacancy) -> RawVacancy:
        soup = BeautifulSoup(html, "lxml")
        article = soup.select_one("#noticia") or soup.select_one("article")
        if not article:
            return base_vacancy

        h1 = article.find("h1")
        if h1:
            h1_text = h1.get_text(" ", strip=True)
            if h1_text and len(h1_text) > len(base_vacancy.title):
                base_vacancy.title = h1_text

        paragraphs = [p.get_text(" ", strip=True) for p in article.find_all("p")]
        clean_paras = [p for p in paragraphs if len(p) > 25]
        full_text = " ".join(clean_paras)

        if clean_paras:
            base_vacancy.summary = " ".join(clean_paras[:3])[:700]

        if base_vacancy.salary_max is None:
            sal = parse_salary_max(full_text)
            if sal:
                base_vacancy.salary_max = sal
                base_vacancy.salary_text = f"até R$ {sal:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

        if base_vacancy.education_level == "nao_informado":
            base_vacancy.education_level = parse_education_level(full_text)

        # Procurar link direto de edital PDF
        for a in article.find_all("a", href=True):
            href = a["href"].strip()
            txt = a.get_text(" ", strip=True).lower()
            if ".pdf" in href.lower() or "edital" in txt:
                if href.startswith("http"):
                    base_vacancy.edital_url = href
                    break

        # Tentar identificar banca organizadora comum
        banca_match = re.search(
            r"(?:banca|organizado\s+pel[ao]|executado\s+pel[ao])\s+(?:o|a)?\s*([A-ZÀ-Ú][A-Za-zÀ-ÿ0-9\s\-]{2,45})",
            full_text,
        )
        if banca_match:
            base_vacancy.banca = banca_match.group(1).strip(" .,:;")

        base_vacancy.raw_text = f"{base_vacancy.raw_text} {full_text[:1500]}".strip()
        return base_vacancy

    async def fetch_vacancies(
        self,
        client: httpx.AsyncClient,
        known_fingerprints: Optional[set[str]] = None,
    ) -> list[RawVacancy]:
        resp = await client.get(self.LIST_URL, headers=DEFAULT_HEADERS)
        resp.raise_for_status()
        items = self.parse_listing_html(resp.content)

        known = known_fingerprints or set()
        to_enrich = [
            item
            for item in items
            if make_fingerprint(item.source, item.external_url, item.title) not in known
        ][: self.MAX_DETAIL_ENRICH]

        sem = asyncio.Semaphore(4)

        async def _enrich(vac: RawVacancy):
            async with sem:
                try:
                    d_resp = await client.get(vac.external_url, headers=DEFAULT_HEADERS, timeout=12.0)
                    if d_resp.status_code == 200:
                        self.parse_detail_html(d_resp.content, vac)
                except Exception:
                    pass

        if to_enrich:
            await asyncio.gather(*(_enrich(v) for v in to_enrich))

        return items
