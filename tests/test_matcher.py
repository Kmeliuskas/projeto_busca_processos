from app.models import Radar, Vacancy
from app.services.matcher import evaluate_match


def _make_vacancy(**kwargs) -> Vacancy:
    defaults = {
        "id": 1,
        "fingerprint": "fp-1",
        "source": "pci_concursos",
        "external_url": "https://exemplo.com/1",
        "title": "Prefeitura de Valinhos - SP",
        "organization": "Prefeitura de Valinhos",
        "category": "Prefeitura",
        "scope_type": "municipal",
        "country": "BR",
        "state_uf": "SP",
        "city": "Valinhos",
        "latitude": -22.9706,
        "longitude": -46.9958,
        "roles_text": "Analista de Sistemas, Enfermeiro",
        "vacancies_count": 20,
        "vacancies_text": "20 vagas",
        "salary_max": 6500.0,
        "salary_text": "até R$ 6.500,00",
        "education_level": "superior",
        "registration_deadline": "20/12/2026",
        "banca": "VUNESP",
        "summary": "Concurso público para diversos cargos.",
        "raw_text": "",
        "status": "new",
    }
    defaults.update(kwargs)
    return Vacancy(**defaults)


def _make_radar(**kwargs) -> Radar:
    defaults = {
        "id": 1,
        "name": "Meu Radar",
        "active": True,
        "keywords": ["analista"],
        "categories": ["Prefeitura", "Banco"],
        "education_levels": ["superior"],
        "min_salary": 4000.0,
        "scope_mode": "radius",
        "center_label": "Campinas - SP",
        "center_lat": -22.9056,
        "center_lon": -47.0608,
        "center_uf": "SP",
        "radius_km": 30.0,
        "include_national_state": True,
        "target_states": [],
        "baseline_completed": True,
    }
    defaults.update(kwargs)
    return Radar(**defaults)


def test_radius_match_within_distance_and_accent_insensitive():
    vac = _make_vacancy(roles_text="Analista de Sistemas")
    radar = _make_radar(keywords=["analista"])
    ok, dist, reason = evaluate_match(vac, radar)
    assert ok is True
    assert dist is not None and dist < 20.0
    assert reason == "within_radius"


def test_radius_excludes_far_city():
    # Rio de Janeiro (~400km de Campinas)
    vac = _make_vacancy(
        title="Prefeitura do Rio de Janeiro - RJ",
        city="Rio de Janeiro",
        state_uf="RJ",
        latitude=-22.9068,
        longitude=-43.1729,
    )
    radar = _make_radar(radius_km=50.0)
    ok, dist, _ = evaluate_match(vac, radar)
    assert ok is False
    assert dist is not None and dist > 300.0


def test_include_national_state_toggle():
    nat_bank = _make_vacancy(
        title="Banco do Brasil - Concurso Nacional",
        organization="Banco do Brasil",
        category="Banco",
        scope_type="national",
        state_uf="BR",
        city=None,
        latitude=-15.7939,
        longitude=-47.8828,
        roles_text="Escriturário / Analista de TI",
    )
    radar_with_nat = _make_radar(include_national_state=True)
    ok1, _, _ = evaluate_match(nat_bank, radar_with_nat)
    assert ok1 is True

    radar_strict = _make_radar(include_national_state=False)
    ok2, _, _ = evaluate_match(nat_bank, radar_strict)
    assert ok2 is False


def test_global_mode_matches_international():
    intl = _make_vacancy(
        title="UN Careers - Data Analyst",
        organization="United Nations",
        category="Órgão Público",
        scope_type="international",
        country="US",
        state_uf=None,
        city="New York",
        latitude=40.7128,
        longitude=-74.0060,
        roles_text="Data Analyst",
    )
    radar = _make_radar(
        keywords=["analyst"],
        categories=[],
        scope_mode="global",
        min_salary=None,
    )
    ok, _, reason = evaluate_match(intl, radar)
    assert ok is True
    assert reason == "global_match"
