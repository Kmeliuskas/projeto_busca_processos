from typing import Optional

from app.models import Radar, Vacancy
from app.services.classifier import normalize_text
from app.services.geo import haversine_km


def _keyword_matches(keyword: str, haystack: str) -> bool:
    norm_kw = normalize_text(keyword)
    if not norm_kw:
        return True
    if norm_kw in haystack:
        return True
    tokens = [t for t in norm_kw.split() if len(t) > 1]
    return bool(tokens) and all(tok in haystack for tok in tokens)


def evaluate_match(vacancy: Vacancy, radar: Radar) -> tuple[bool, Optional[float], str]:
    """
    Avalia se uma vaga corresponde aos critérios de um Radar.
    Retorna (matched, distance_km, reason).
    """
    distance_km: Optional[float] = None
    if (
        radar.center_lat is not None
        and radar.center_lon is not None
        and vacancy.latitude is not None
        and vacancy.longitude is not None
    ):
        distance_km = haversine_km(
            radar.center_lat,
            radar.center_lon,
            vacancy.latitude,
            vacancy.longitude,
        )

    # 1. Palavras-chave (se preenchidas, ao menos uma deve bater)
    keywords = [k.strip() for k in (radar.keywords or []) if k and k.strip()]
    if keywords:
        haystack = normalize_text(
            " ".join(
                [
                    vacancy.title or "",
                    vacancy.organization or "",
                    vacancy.roles_text or "",
                    vacancy.summary or "",
                    vacancy.category or "",
                    vacancy.city or "",
                    vacancy.state_uf or "",
                    vacancy.banca or "",
                ]
            )
        )
        if not any(_keyword_matches(kw, haystack) for kw in keywords):
            return False, distance_km, "keyword_mismatch"

    # 2. Categorias (Prefeitura, Banco, Federal, etc.)
    categories = [normalize_text(c) for c in (radar.categories or []) if c]
    if categories:
        if normalize_text(vacancy.category) not in categories:
            return False, distance_km, "category_mismatch"

    # 3. Escolaridade
    edu_filters = [normalize_text(e) for e in (radar.education_levels or []) if e]
    if edu_filters:
        v_edu = normalize_text(vacancy.education_level)
        if v_edu not in ("todos", "nao_informado") and v_edu not in edu_filters:
            return False, distance_km, "education_mismatch"

    # 4. Salário mínimo
    if radar.min_salary and radar.min_salary > 0 and vacancy.salary_max is not None:
        if vacancy.salary_max < radar.min_salary:
            return False, distance_km, "salary_below_min"

    # 5. Alcance geográfico
    scope_mode = radar.scope_mode or "radius"
    if scope_mode == "global":
        return True, distance_km, "global_match"

    if scope_mode == "states":
        target_states = {s.upper() for s in (radar.target_states or []) if s}
        if vacancy.state_uf and vacancy.state_uf.upper() in target_states:
            return True, distance_km, "state_match"
        if radar.include_national_state and vacancy.scope_type == "national":
            return True, distance_km, "national_match"
        return False, distance_km, "outside_states"

    # scope_mode == "radius"
    if distance_km is not None and distance_km <= float(radar.radius_km or 50.0):
        # Evitar confundir ponto central nacional/estadual como "dentro do raio municipal" se toggle desligado,
        # exceto quando a vaga realmente está na cidade/coordenada do centro!
        if vacancy.scope_type in ("national", "state") and not radar.include_national_state:
            return False, distance_km, "scope_excluded_by_strict_radius"
        return True, distance_km, "within_radius"

    if radar.include_national_state:
        if vacancy.scope_type == "national":
            return True, distance_km, "national_included"
        if (
            vacancy.scope_type == "state"
            and radar.center_uf
            and vacancy.state_uf
            and vacancy.state_uf.upper() == radar.center_uf.upper()
        ):
            return True, distance_km, "state_included"

    return False, distance_km, "outside_radius"
