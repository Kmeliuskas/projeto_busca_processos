from app.services.classifier import (
    classify_category,
    normalize_text,
    parse_education_level,
    parse_salary_max,
    parse_vacancies_count,
)
from app.services.geo import extract_location, haversine_km, search_local_places


def test_normalize_text_removes_accents():
    assert normalize_text("São Paulo — Educação") == "sao paulo — educacao"


def test_classify_categories():
    assert classify_category("Prefeitura de Campinas abre concurso", "Prefeitura de Campinas") == "Prefeitura"
    assert classify_category("Banco do Brasil anuncia edital", "Banco do Brasil") == "Banco"
    assert classify_category("Concurso Caixa Econômica Federal", "Caixa") == "Banco"
    assert classify_category("IBGE abre seleção nacional", "IBGE") == "Federal"
    assert classify_category("Tribunal de Justiça de SP", "TJSP") == "Tribunal"


def test_parsers_salary_vacancies_education():
    assert parse_salary_max("300 vagas até R$ 10.354,29") == 10354.29
    assert parse_salary_max("salários de até R$ 17,7 mil") == 17700.0
    assert parse_vacancies_count("1.000 vagas") == 1000
    assert parse_vacancies_count("450") == 450
    assert parse_education_level("Superior") == "superior"
    assert parse_education_level("Médio / Técnico / Superior") == "todos"


def test_geo_haversine_and_extract_location():
    # Campinas -> São Paulo (~85-95 km em linha reta)
    dist = haversine_km(-22.9056, -47.0608, -23.5505, -46.6333)
    assert 80.0 <= dist <= 105.0

    loc = extract_location("Prefeitura de Campinas - SP abre concurso público")
    assert loc["scope_type"] == "municipal"
    assert loc["city"] == "Campinas"
    assert loc["state_uf"] == "SP"
    assert loc["latitude"] is not None

    loc2 = extract_location(
        "Prefeitura de Campinas Prefeitura de Campinas 50 vagas",
        hint_uf="SP",
        title_org="Prefeitura de Campinas",
    )
    assert loc2["scope_type"] == "municipal"
    assert loc2["city"] == "Campinas"
    assert loc2["state_uf"] == "SP"

    nat = extract_location("Banco do Brasil abre edital nacional")
    assert nat["scope_type"] == "national"
    assert nat["state_uf"] == "BR"

    places = search_local_places("Campinas, SP")
    assert len(places) >= 1
    assert places[0].city == "Campinas"
    assert places[0].uf == "SP"
