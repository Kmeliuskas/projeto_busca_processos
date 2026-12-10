import asyncio
import base64
import pytest

from app.config import get_settings
from app.connectors.base import RawVacancy
from app.connectors.registry import registry
from app.models import AlertLog, Radar
from app.services import scanner


def test_radar_crud_and_anti_flood_live_alerts(api_client, test_db_session, monkeypatch):
    # 1. Criar Radar monitorando "analista" em Campinas (50 km)
    r_resp = api_client.post(
        "/api/radars",
        json={
            "name": "Analista Campinas",
            "active": True,
            "keywords": ["analista"],
            "categories": ["Prefeitura", "Banco"],
            "education_levels": [],
            "min_salary": None,
            "scope_mode": "radius",
            "center_label": "Campinas - SP",
            "center_lat": -22.9056,
            "center_lon": -47.0608,
            "center_uf": "SP",
            "radius_km": 50,
            "include_national_state": True,
            "target_states": [],
        },
    )
    assert r_resp.status_code == 201
    radar_data = r_resp.json()
    assert radar_data["baseline_completed"] is True

    # Resetar baseline para testar carga inicial sem flood no primeiro scan
    with test_db_session() as db:
        rad = db.get(Radar, radar_data["id"])
        rad.baseline_completed = False
        db.commit()

    class FakeConnector:
        id = "fake_source"
        name = "Fake"
        region = "BR"
        description = "Fake"

        def __init__(self, batch):
            self.batch = batch

        async def fetch_vacancies(self, client, known_fingerprints=None):
            return self.batch

    batch_1 = [
        RawVacancy(
            source="fake_source",
            external_url="https://exemplo.com/v1",
            title="Prefeitura de Campinas - SP abre vaga para Analista",
            organization="Prefeitura de Campinas",
            roles_text="Analista Administrativo",
            salary_max=5000.0,
            salary_text="R$ 5.000,00",
            education_level="superior",
        )
    ]
    monkeypatch.setattr(registry, "get_enabled", lambda _eff: [FakeConnector(batch_1)])

    # Primeira varredura: baseline (0 alertas ao vivo disparados)
    res1 = asyncio.run(scanner.run_scan(trigger="test"))
    assert res1["new_vacancies"] == 1
    assert res1["alerts_triggered"] == 0

    # Segunda varredura: surge nova vaga do Banco do Brasil correspondente -> dispara alerta ao vivo!
    batch_2 = batch_1 + [
        RawVacancy(
            source="fake_source",
            external_url="https://exemplo.com/v2",
            title="Banco do Brasil abre seleção nacional para Analista de TI",
            organization="Banco do Brasil",
            scope_type_hint="national",
            roles_text="Analista de TI",
            salary_max=9000.0,
            salary_text="R$ 9.000,00",
            education_level="superior",
        )
    ]
    monkeypatch.setattr(registry, "get_enabled", lambda _eff: [FakeConnector(batch_2)])

    res2 = asyncio.run(scanner.run_scan(trigger="test"))
    assert res2["new_vacancies"] == 1
    assert res2["alerts_triggered"] == 1

    # Verificar alertas via API
    alerts_resp = api_client.get("/api/alerts")
    assert alerts_resp.status_code == 200
    alerts = alerts_resp.json()
    assert len(alerts) == 2
    live_alerts = [a for a in alerts if not a["is_baseline"]]
    assert len(live_alerts) == 1
    assert "Abriu uma vaga Banco do Brasil" in live_alerts[0]["message"]

    # Verificar busca na API de vagas e atualização de status
    v_resp = api_client.get("/api/vacancies?q=Banco&scope_mode=global")
    assert v_resp.status_code == 200
    v_data = v_resp.json()
    assert v_data["total"] == 1
    vac_id = v_data["items"][0]["id"]

    patch_resp = api_client.patch(f"/api/vacancies/{vac_id}/status", json={"status": "favorite"})
    assert patch_resp.status_code == 200
    assert patch_resp.json()["status"] == "favorite"

    # Conferir endpoint de geo e status
    geo_resp = api_client.get("/api/geo/search?q=Campinas&global_mode=false")
    assert geo_resp.status_code == 200
    assert geo_resp.json()[0]["city"] == "Campinas"

    st_resp = api_client.get("/api/status")
    assert st_resp.status_code == 200
    assert st_resp.json()["total_vacancies"] == 2


def test_health_and_optional_basic_auth(api_client, monkeypatch):
    # Sem senha configurada, /api/health e /api/status respondem 200
    assert api_client.get("/api/health").status_code == 200

    monkeypatch.setenv("PANEL_USER", "admin")
    monkeypatch.setenv("PANEL_PASSWORD", "segredo123")
    get_settings.cache_clear()
    try:
        # /api/health continua livre mesmo com senha ativa
        assert api_client.get("/api/health").status_code == 200

        # /api/status exige Basic Auth
        unauth = api_client.get("/api/status")
        assert unauth.status_code == 401

        wrong = api_client.get(
            "/api/status",
            headers={"Authorization": "Basic " + base64.b64encode(b"admin:errada").decode("ascii")},
        )
        assert wrong.status_code == 401

        ok = api_client.get(
            "/api/status",
            headers={"Authorization": "Basic " + base64.b64encode(b"admin:segredo123").decode("ascii")},
        )
        assert ok.status_code == 200
    finally:
        monkeypatch.delenv("PANEL_USER", raising=False)
        monkeypatch.delenv("PANEL_PASSWORD", raising=False)
        get_settings.cache_clear()
