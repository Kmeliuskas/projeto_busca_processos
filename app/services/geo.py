import json
import math
import re
from functools import lru_cache
from typing import Optional

import httpx

from app.config import get_settings
from app.schemas import GeoPlaceOut
from app.services.classifier import normalize_text


UF_SET = {
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA",
    "MT", "MS", "MG", "PA", "PB", "PR", "PE", "PI", "RJ", "RN",
    "RS", "RO", "RR", "SC", "SP", "SE", "TO",
}

STATE_NAME_TO_UF = {
    "acre": "AC",
    "alagoas": "AL",
    "amapa": "AP",
    "amazonas": "AM",
    "bahia": "BA",
    "ceara": "CE",
    "distrito federal": "DF",
    "espirito santo": "ES",
    "goias": "GO",
    "maranhao": "MA",
    "mato grosso": "MT",
    "mato grosso do sul": "MS",
    "minas gerais": "MG",
    "para": "PA",
    "paraiba": "PB",
    "parana": "PR",
    "pernambuco": "PE",
    "piaui": "PI",
    "rio de janeiro": "RJ",
    "rio grande do norte": "RN",
    "rio grande do sul": "RS",
    "rondonia": "RO",
    "roraima": "RR",
    "santa catarina": "SC",
    "sao paulo": "SP",
    "sergipe": "SE",
    "tocantins": "TO",
}

_NOMINATIM_CACHE: dict[str, list[GeoPlaceOut]] = {}


class GeoIndex:
    """Índice em memória dos municípios brasileiros para geocodificação rápida."""

    def __init__(self, municipios: list[dict]):
        self.municipios = municipios
        self.by_ibge: dict[str, dict] = {}
        self.by_name_uf: dict[tuple[str, str], dict] = {}
        self.by_name: dict[str, list[dict]] = {}
        self.by_uf: dict[str, list[dict]] = {}
        self.capitals_by_uf: dict[str, dict] = {}

        for m in municipios:
            ibge = str(m.get("ibge", ""))
            uf = str(m.get("uf", "")).upper()
            nome = str(m.get("nome", ""))
            norm = normalize_text(nome)
            entry = {
                "ibge": ibge,
                "nome": nome,
                "uf": uf,
                "lat": float(m["lat"]),
                "lon": float(m["lon"]),
                "capital": bool(m.get("capital", False)),
                "norm": norm,
            }
            if ibge:
                self.by_ibge[ibge] = entry
            if norm and uf:
                self.by_name_uf[(norm, uf)] = entry
            if norm:
                self.by_name.setdefault(norm, []).append(entry)
            if norm and uf:
                self.by_uf.setdefault(uf, []).append(entry)
            if entry["capital"] and uf:
                self.capitals_by_uf[uf] = entry

        for uf_list in self.by_uf.values():
            uf_list.sort(key=lambda item: len(item["norm"]), reverse=True)

    def lookup_ibge(self, ibge_code: str) -> Optional[dict]:
        return self.by_ibge.get(str(ibge_code))

    def lookup_city(self, city_name: str, uf: Optional[str] = None) -> Optional[dict]:
        norm = normalize_text(city_name)
        if not norm:
            return None
        if uf:
            uf_up = uf.upper()
            if (norm, uf_up) in self.by_name_uf:
                return self.by_name_uf[(norm, uf_up)]
        candidates = self.by_name.get(norm, [])
        if len(candidates) == 1:
            return candidates[0]
        if uf and candidates:
            for c in candidates:
                if c["uf"] == uf.upper():
                    return c
        if candidates:
            # Prefer capital if ambiguous without UF
            for c in candidates:
                if c["capital"]:
                    return c
            return candidates[0]
        return None

    def get_state_center(self, uf: str) -> Optional[dict]:
        return self.capitals_by_uf.get(uf.upper())


@lru_cache
def get_geo_index() -> GeoIndex:
    path = get_settings().MUNICIPIOS_FILE
    if not path.exists():
        return GeoIndex([])
    data = json.loads(path.read_text(encoding="utf-8"))
    return GeoIndex(data)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calcula distância geodésica em km entre duas coordenadas."""
    r = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lam = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2.0) ** 2
    return round(2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a)), 2)


def _extract_uf_from_text(text: str) -> Optional[str]:
    if not text:
        return None
    # Padrões explícitos como "- SP", "(MG)", "/RJ", " de GO "
    patterns = [
        r"[-/(]\s*([A-Z]{2})\s*\)?(?:\b|$)",
        r"\b([A-Z]{2})\b\s*$",
    ]
    for pat in patterns:
        m = re.search(pat, text.strip())
        if m and m.group(1) in UF_SET:
            return m.group(1)

    norm = normalize_text(text)
    for name, uf in STATE_NAME_TO_UF.items():
        if re.search(rf"\b(?:estado\s+d[eo]\s+|em\s+|no\s+|na\s+|do\s+|da\s+)?{re.escape(name)}\b", norm):
            # Evitar confundir "São Paulo" cidade vs estado se não tiver indicação de estado,
            # mas como UF é SP de qualquer forma, ajuda na detecção!
            return uf
    return None


def extract_location(
    text: str,
    hint_uf: Optional[str] = None,
    hint_city: Optional[str] = None,
    ibge_code: Optional[str] = None,
    title_org: Optional[str] = None,
) -> dict:
    """
    Resolve abrangência (municipal, state, national, international), UF, cidade,
    código IBGE e coordenadas geográficas para uma vaga.
    """
    idx = get_geo_index()
    uf = hint_uf.upper() if hint_uf and hint_uf.upper() in UF_SET else None

    if ibge_code:
        m = idx.lookup_ibge(ibge_code)
        if m:
            return {
                "scope_type": "municipal",
                "country": "BR",
                "state_uf": m["uf"],
                "city": m["nome"],
                "ibge_code": m["ibge"],
                "latitude": m["lat"],
                "longitude": m["lon"],
            }

    if hint_city:
        m = idx.lookup_city(hint_city, uf)
        if m:
            return {
                "scope_type": "municipal",
                "country": "BR",
                "state_uf": m["uf"],
                "city": m["nome"],
                "ibge_code": m["ibge"],
                "latitude": m["lat"],
                "longitude": m["lon"],
            }

    norm_text = normalize_text(text)

    # Indicadores de abrangência nacional
    national_markers = (
        "nacional",
        "todo o brasil",
        "varios estados",
        "banco do brasil",
        "caixa economica",
        "correios",
        "ibge",
        "inss",
        "receita federal",
        "ministerio da",
        "ministerio do",
        "conselho federal",
        "cofen",
        "confef",
        "bacen",
        "anpd",
        "ebserh",
    )
    if not uf and any(marker in norm_text for marker in national_markers):
        return {
            "scope_type": "national",
            "country": "BR",
            "state_uf": "BR",
            "city": None,
            "ibge_code": None,
            "latitude": -15.793889,
            "longitude": -47.882778,
        }

    detected_uf = uf or _extract_uf_from_text(text)

    # Tentar extrair nome de município de padrões comuns brasileiros (priorizando title_org limpo)
    search_sources = [title_org, text] if title_org else [text]
    city_patterns = [
        r"(?:prefeitura(?:\s+municipal)?|camara(?:\s+municipal)?|municipio|saae|samae|autarquia)\s+(?:de|da|do|das|dos)\s+([A-Za-zÀ-ÿ0-9'´`\- ]+?)(?:\s*[-/(]\s*[A-Z]{2}|\s+abre|\s+divulga|\s+lanca|\s+com|\s+para|\s*\||\s*$)",
        r"([A-Za-zÀ-ÿ'´`\- ]{3,40})\s*[-/]\s*([A-Z]{2})\b",
    ]
    for src in search_sources:
        for pat in city_patterns:
            for match in re.finditer(pat, src, re.IGNORECASE):
                cand_city = match.group(1).strip(" -–—,:.")
                cand_uf = detected_uf
                if match.lastindex and match.lastindex >= 2 and match.group(2).upper() in UF_SET:
                    cand_uf = match.group(2).upper()
                cand_city = re.sub(r"^(?:municipal\s+de|de|da|do)\s+", "", cand_city, flags=re.IGNORECASE).strip()
                m = idx.lookup_city(cand_city, cand_uf)
                if m:
                    return {
                        "scope_type": "municipal",
                        "country": "BR",
                        "state_uf": m["uf"],
                        "city": m["nome"],
                        "ibge_code": m["ibge"],
                        "latitude": m["lat"],
                        "longitude": m["lon"],
                    }

    # Busca direta pelos municípios da UF detectada no título/órgão
    if detected_uf and detected_uf in idx.by_uf:
        norm_title = normalize_text(title_org or text)
        state_only_markers = (
            "governo do estado",
            "secretaria de estado",
            "policia militar",
            "policia civil",
            "detran",
            "sefaz",
            "tribunal de justica",
            "ministerio publico do estado",
        )
        if not any(sm in norm_title for sm in state_only_markers):
            for m in idx.by_uf[detected_uf]:
                if len(m["norm"]) >= 4 and re.search(rf"\b{re.escape(m['norm'])}\b", norm_title):
                    return {
                        "scope_type": "municipal",
                        "country": "BR",
                        "state_uf": m["uf"],
                        "city": m["nome"],
                        "ibge_code": m["ibge"],
                        "latitude": m["lat"],
                        "longitude": m["lon"],
                    }

    # Se não achou cidade específica mas tem UF, verificar se é nacional ou estadual
    if detected_uf:
        center = idx.get_state_center(detected_uf)
        return {
            "scope_type": "state",
            "country": "BR",
            "state_uf": detected_uf,
            "city": None,
            "ibge_code": None,
            "latitude": center["lat"] if center else None,
            "longitude": center["lon"] if center else None,
        }

    return {
        "scope_type": "national",
        "country": "BR",
        "state_uf": "BR",
        "city": None,
        "ibge_code": None,
        "latitude": -15.793889,
        "longitude": -47.882778,
    }


def search_local_places(query: str, limit: int = 10) -> list[GeoPlaceOut]:
    """Busca rápida em memória nos ~5.570 municípios brasileiros."""
    norm_q = normalize_text(query)
    if not norm_q:
        return []

    idx = get_geo_index()
    # Permitir busca no formato "campinas sp" ou "campinas, sp"
    parts = [p.strip() for p in re.split(r"[,/-]+", norm_q) if p.strip()]
    city_q = parts[0]
    uf_q = parts[1].upper() if len(parts) > 1 and parts[1].upper() in UF_SET else None

    scored: list[tuple[int, dict]] = []
    for m in idx.municipios:
        norm_name = normalize_text(m["nome"])
        uf = m["uf"]
        if uf_q and uf != uf_q:
            continue
        if norm_name == city_q:
            score = 0
        elif norm_name.startswith(city_q):
            score = 1
        elif city_q in norm_name:
            score = 2
        else:
            continue
        if m.get("capital"):
            score -= 0.5
        scored.append((score, m))

    scored.sort(key=lambda item: (item[0], len(item[1]["nome"]), item[1]["nome"]))
    return [
        GeoPlaceOut(
            label=f"{m['nome']} - {m['uf']}",
            city=m["nome"],
            uf=m["uf"],
            country="BR",
            ibge=str(m["ibge"]),
            lat=float(m["lat"]),
            lon=float(m["lon"]),
        )
        for _, m in scored[:limit]
    ]


async def search_places(query: str, include_global: bool = True, limit: int = 10) -> list[GeoPlaceOut]:
    """Busca cidades no índice brasileiro e opcionalmente no Nominatim (global)."""
    local_results = search_local_places(query, limit=limit)
    if not include_global or len(local_results) >= 5:
        return local_results

    cache_key = normalize_text(query)
    if cache_key in _NOMINATIM_CACHE:
        remote = _NOMINATIM_CACHE[cache_key]
    else:
        remote = []
        try:
            async with httpx.AsyncClient(timeout=6.0) as client:
                resp = await client.get(
                    "https://nominatim.openstreetmap.org/search",
                    params={"q": query, "format": "json", "limit": 5, "addressdetails": 1},
                    headers={"User-Agent": "RadarConcursos/1.0 (https://github.com/radar-concursos)"},
                )
                if resp.status_code == 200:
                    for item in resp.json():
                        addr = item.get("address", {})
                        city = (
                            addr.get("city")
                            or addr.get("town")
                            or addr.get("municipality")
                            or addr.get("village")
                            or item.get("display_name", "").split(",")[0]
                        )
                        country_code = str(addr.get("country_code", "")).upper() or "INTL"
                        remote.append(
                            GeoPlaceOut(
                                label=item.get("display_name", city)[:100],
                                city=city,
                                uf=addr.get("state_code"),
                                country=country_code,
                                ibge=None,
                                lat=float(item["lat"]),
                                lon=float(item["lon"]),
                            )
                        )
            _NOMINATIM_CACHE[cache_key] = remote
        except Exception:
            remote = []

    seen_labels = {r.label.lower() for r in local_results}
    combined = list(local_results)
    for r in remote:
        if r.label.lower() not in seen_labels:
            combined.append(r)
            seen_labels.add(r.label.lower())
    return combined[:limit]
