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
from app.services.geo import STATE_NAME_TO_UF, UF_SET
from app.services.classifier import normalize_text


class ConcursosBrasilConnector(BaseConnector):
    id = "concursos_brasil"
    name = "Concursos no Brasil"
    region = "Brasil (Nacional, Estados e Municípios)"
    description = "Portal nacional com listagens separadas por estado e editais detalhados de órgãos públicos."

    LIST_URL = "https://concursosnobrasil.com/concursos/"
    MAX_LIST_ITEMS = 120
    MAX_DETAIL_ENRICH = 15

    @staticmethod
    def _uf_from_url_or_heading(url: str, heading_text: str) -> Optional[str]:
        m = re.search(r"/concursos/([a-z]{2})/", url.lower())
        if m:
            code = m.group(1).upper()
            if code == "BR":
                return "BR"
            if code in UF_SET:
                return code

        norm_h = normalize_text(heading_text)
        if "nacional" in norm_h or "brasil" in norm_h:
            return "BR"
        for name, uf in STATE_NAME_TO_UF.items():
            if name in norm_h:
                return uf
        return None

    @classmethod
    def parse_listing_html(cls, html: bytes | str) -> list[RawVacancy]:
        soup = BeautifulSoup(html, "lxml")
        results: list[RawVacancy] = []
        seen_urls: set[str] = set()

        for table in soup.find_all("table"):
            prev_heading = table.find_previous(["h2", "h3", "h4"])
            heading_text = prev_heading.get_text(" ", strip=True) if prev_heading else ""

            for row in table.find_all("tr"):
                cols = row.find_all("td")
                if len(cols) < 2:
                    continue
                org_col = cols[0]
                vagas_col = cols[1]
                a = org_col.find("a", href=True)
                if not a:
                    continue

                href = a["href"].strip()
                if not href or href in seen_urls or "/concursos/" not in href:
                    continue

                org_text = org_col.get_text(" ", strip=True)
                # Evitar falsos alertas para concursos apenas "previstos" sem edital aberto
                if "previsto" in org_text.lower():
                    continue

                seen_urls.add(href)
                org_name = a.get_text(" ", strip=True) or org_text
                vagas_str = vagas_col.get_text(" ", strip=True)
                vac_count = parse_vacancies_count(vagas_str)
                uf_hint = cls._uf_from_url_or_heading(href, heading_text)

                results.append(
                    RawVacancy(
                        source=cls.id,
                        external_url=href,
                        title=f"Concurso {org_name}",
                        organization=org_name,
                        hint_uf=None if uf_hint == "BR" else uf_hint,
                        scope_type_hint="national" if uf_hint == "BR" else None,
                        vacancies_count=vac_count,
                        vacancies_text=f"{vagas_str} vagas" if vagas_str and vagas_str != "-" else "",
                        summary=f"Edital aberto para {org_name}" + (f" ({vagas_str} vagas)." if vagas_str else "."),
                        raw_text=f"{org_name} {heading_text} {vagas_str}",
                    )
                )
                if len(results) >= cls.MAX_LIST_ITEMS:
                    return results

        return results

    @staticmethod
    def parse_detail_html(html: bytes | str, base_vacancy: RawVacancy) -> RawVacancy:
        soup = BeautifulSoup(html, "lxml")
        h1 = soup.find("h1")
        if h1:
            h1_text = h1.get_text(" ", strip=True)
            if h1_text:
                base_vacancy.title = h1_text

        article = soup.find("article") or soup.find("main")
        if not article:
            return base_vacancy

        # Verificar classes de cidade/estado do WordPress (ex: cidade-brasilia, category-df)
        classes = article.get("class") or []
        for cls_name in classes:
            if cls_name.startswith("category-") and len(cls_name) == len("category-") + 2:
                uf = cls_name.split("-", 1)[1].upper()
                if uf in UF_SET and not base_vacancy.hint_uf:
                    base_vacancy.hint_uf = uf
            elif cls_name.startswith("cidade-") and not base_vacancy.hint_city:
                base_vacancy.hint_city = cls_name.split("-", 1)[1].replace("-", " ").title()

        paragraphs = [p.get_text(" ", strip=True) for p in article.find_all("p")]
        clean_paras = [
            p for p in paragraphs
            if len(p) > 30 and "continua depois da publicidade" not in p.lower()
        ]
        full_text = " ".join(clean_paras)

        if clean_paras:
            base_vacancy.summary = " ".join(clean_paras[:3])[:700]

        sal = parse_salary_max(f"{base_vacancy.title} {full_text}")
        if sal and (base_vacancy.salary_max is None or sal > base_vacancy.salary_max):
            base_vacancy.salary_max = sal
            base_vacancy.salary_text = f"até R$ {sal:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

        if base_vacancy.vacancies_count is None:
            vc = parse_vacancies_count(f"{base_vacancy.title} {full_text}")
            if vc:
                base_vacancy.vacancies_count = vc
                base_vacancy.vacancies_text = f"{vc} vagas"

        if base_vacancy.education_level == "nao_informado":
            base_vacancy.education_level = parse_education_level(full_text)

        # Prazo de inscrição
        prazo_match = re.search(
            r"inscri[çc][õo]es?\s+(?:seguem\s+abertas\s+)?(?:até|at[eé]\s+o\s+dia)\s+(\d{1,2}\s+de\s+[a-zç]+\s+de\s+\d{4}|\d{2}/\d{2}/\d{4})",
            full_text,
            re.IGNORECASE,
        )
        if prazo_match:
            base_vacancy.registration_deadline = prazo_match.group(1)

        # Link do edital / página oficial
        for a in article.find_all("a", href=True):
            href = a["href"].strip()
            txt = a.get_text(" ", strip=True).lower()
            if (".pdf" in href.lower() or "edital" in txt) and "concursosnobrasil.com" not in href:
                base_vacancy.edital_url = href
                break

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
