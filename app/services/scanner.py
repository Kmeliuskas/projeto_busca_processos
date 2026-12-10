import asyncio
from datetime import datetime, timezone
import logging
from typing import Optional

import httpx
from sqlalchemy.orm import Session

from app.connectors.base import RawVacancy
from app.connectors.registry import registry
from app.database import SessionLocal
from app.models import AlertLog, Radar, ScanRun, Vacancy
from app.services.classifier import classify_category
from app.services.events import event_bus
from app.services.geo import extract_location
from app.services.matcher import evaluate_match
from app.services.settings_store import get_effective_settings
from app.services.telegram_bot import telegram_service

logger = logging.getLogger(__name__)

scan_lock = asyncio.Lock()


def _upsert_vacancy(db: Session, raw: RawVacancy) -> tuple[Vacancy, bool]:
    """Insere nova vaga ou atualiza campos faltantes de vaga existente."""
    fp = raw.fingerprint
    existing = db.query(Vacancy).filter(Vacancy.fingerprint == fp).first()

    loc = extract_location(
        f"{raw.title} {raw.organization} {raw.raw_text[:400]}",
        hint_uf=raw.hint_uf,
        hint_city=raw.hint_city,
        ibge_code=raw.ibge_code,
        title_org=f"{raw.title} | {raw.organization}",
    )
    if raw.scope_type_hint == "national" and loc["scope_type"] != "municipal":
        loc["scope_type"] = "national"
        loc["state_uf"] = "BR"

    category = classify_category(raw.title, raw.organization, raw.summary)

    if existing:
        if existing.scope_type != "municipal" and loc["scope_type"] == "municipal":
            existing.scope_type = loc["scope_type"]
            existing.state_uf = loc["state_uf"]
            existing.city = loc["city"]
            existing.ibge_code = loc["ibge_code"]
            existing.latitude = loc["latitude"]
            existing.longitude = loc["longitude"]
        if raw.summary and len(raw.summary) > len(existing.summary or ""):
            existing.summary = raw.summary
        if raw.edital_url and not existing.edital_url:
            existing.edital_url = raw.edital_url
        if raw.salary_max and not existing.salary_max:
            existing.salary_max = raw.salary_max
            existing.salary_text = raw.salary_text
        if raw.vacancies_count and not existing.vacancies_count:
            existing.vacancies_count = raw.vacancies_count
            existing.vacancies_text = raw.vacancies_text
        if raw.registration_deadline and not existing.registration_deadline:
            existing.registration_deadline = raw.registration_deadline
        if raw.banca and not existing.banca:
            existing.banca = raw.banca
        return existing, False

    vac = Vacancy(
        fingerprint=fp,
        source=raw.source,
        external_url=raw.external_url,
        edital_url=raw.edital_url,
        title=raw.title[:510],
        organization=(raw.organization or raw.title)[:254],
        category=category,
        scope_type=loc["scope_type"],
        country=raw.country or loc["country"] or "BR",
        state_uf=loc["state_uf"],
        city=loc["city"],
        ibge_code=loc["ibge_code"],
        latitude=loc["latitude"],
        longitude=loc["longitude"],
        roles_text=raw.roles_text,
        vacancies_count=raw.vacancies_count,
        vacancies_text=raw.vacancies_text,
        salary_max=raw.salary_max,
        salary_text=raw.salary_text,
        education_level=raw.education_level or "nao_informado",
        registration_deadline=raw.registration_deadline,
        banca=raw.banca,
        summary=raw.summary,
        raw_text=raw.raw_text[:2000],
        status="new",
        published_at=raw.published_at,
    )
    db.add(vac)
    db.flush()
    return vac, True


async def evaluate_radar_baseline(db: Session, radar: Radar, send_telegram: bool = True) -> int:
    """
    Avalia um Radar recém-criado contra vagas já salvas no banco sem gerar flood.
    Marca baseline_completed=True e envia no máximo 1 resumo no Telegram.
    """
    if not radar.active:
        return 0

    vacancies = db.query(Vacancy).filter(Vacancy.status != "ignored").all()
    existing_pairs = {
        row[0]
        for row in db.query(AlertLog.vacancy_id).filter(AlertLog.radar_id == radar.id).all()
    }
    matched_vacs: list[Vacancy] = []

    for vac in vacancies:
        if vac.id in existing_pairs:
            continue
        matched, dist_km, _ = evaluate_match(vac, radar)
        if matched:
            msg = f"Abriu uma vaga {vac.title} correspondente com o que você precisa!"
            db.add(
                AlertLog(
                    radar_id=radar.id,
                    vacancy_id=vac.id,
                    message=msg,
                    distance_km=dist_km,
                    telegram_sent=False,
                    is_baseline=True,
                )
            )
            matched_vacs.append(vac)

    radar.baseline_completed = True
    db.commit()

    if send_telegram and matched_vacs:
        await telegram_service.send_baseline_summary(radar.name, len(matched_vacs), matched_vacs)
    return len(matched_vacs)


async def run_scan(trigger: str = "scheduled") -> dict:
    """Executa varredura completa em todos os conectores habilitados."""
    if scan_lock.locked():
        return {"status": "already_running"}

    async with scan_lock:
        started_at = datetime.now(timezone.utc)
        event_bus.publish("scan_started", {"trigger": trigger})

        with SessionLocal() as db:
            scan_run = ScanRun(started_at=started_at, status="running", sources_checked=[])
            db.add(scan_run)
            db.commit()
            db.refresh(scan_run)
            scan_id = scan_run.id

            eff = get_effective_settings(db)
            enabled_connectors = registry.get_enabled(eff)
            known_fps = {row[0] for row in db.query(Vacancy.fingerprint).all()}

        raw_items: list[RawVacancy] = []
        errors: list[str] = []
        sources_checked = [c.id for c in enabled_connectors]

        async with httpx.AsyncClient(timeout=25.0, follow_redirects=True) as client:
            tasks = [c.fetch_vacancies(client, known_fingerprints=known_fps) for c in enabled_connectors]
            results = await asyncio.gather(*tasks, return_exceptions=True)

        for conn, res in zip(enabled_connectors, results):
            if isinstance(res, Exception):
                err_msg = f"{conn.id}: {type(res).__name__}: {res}"
                logger.warning("Erro no conector %s", err_msg)
                errors.append(err_msg)
            else:
                raw_items.extend(res)

        new_vacancies: list[Vacancy] = []
        alerts_to_notify: list[tuple[int, Vacancy, str, Optional[float], str]] = []
        baseline_summaries: list[tuple[str, int, list[Vacancy]]] = []

        with SessionLocal() as db:
            # Deduplicar por fingerprint dentro do mesmo ciclo de coleta
            dedup_raw: dict[str, RawVacancy] = {}
            for item in raw_items:
                dedup_raw[item.fingerprint] = item

            for item in dedup_raw.values():
                vac, created = _upsert_vacancy(db, item)
                if created:
                    new_vacancies.append(vac)
            db.commit()
            for v in new_vacancies:
                db.refresh(v)

            active_radars = db.query(Radar).filter(Radar.active.is_(True)).all()
            for radar in active_radars:
                if not radar.baseline_completed:
                    # Primeira varredura deste Radar: carrega tudo sem flood
                    all_vacs = db.query(Vacancy).filter(Vacancy.status != "ignored").all()
                    existing_ids = {
                        r[0] for r in db.query(AlertLog.vacancy_id).filter(AlertLog.radar_id == radar.id).all()
                    }
                    matched_base: list[Vacancy] = []
                    for vac in all_vacs:
                        if vac.id in existing_ids:
                            continue
                        ok, dist_km, _ = evaluate_match(vac, radar)
                        if ok:
                            msg = f"Abriu uma vaga {vac.title} correspondente com o que você precisa!"
                            db.add(
                                AlertLog(
                                    radar_id=radar.id,
                                    vacancy_id=vac.id,
                                    message=msg,
                                    distance_km=dist_km,
                                    telegram_sent=False,
                                    is_baseline=True,
                                )
                            )
                            matched_base.append(vac)
                    radar.baseline_completed = True
                    if matched_base:
                        baseline_summaries.append((radar.name, len(matched_base), matched_base))
                else:
                    # Varreduras subsequentes: alerta individual para cada vaga nova!
                    for vac in new_vacancies:
                        exists = (
                            db.query(AlertLog)
                            .filter(AlertLog.radar_id == radar.id, AlertLog.vacancy_id == vac.id)
                            .first()
                        )
                        if exists:
                            continue
                        ok, dist_km, _ = evaluate_match(vac, radar)
                        if ok:
                            msg = f"Abriu uma vaga {vac.title} correspondente com o que você precisa!"
                            alert = AlertLog(
                                radar_id=radar.id,
                                vacancy_id=vac.id,
                                message=msg,
                                distance_km=dist_km,
                                telegram_sent=False,
                                is_baseline=False,
                            )
                            db.add(alert)
                            db.flush()
                            alerts_to_notify.append((alert.id, vac, radar.name, dist_km, msg))

            db.commit()

            # Disparar eventos SSE e notificações Telegram fora da transação principal
            sent_alert_ids: list[int] = []
            for alert_id, vac, radar_name, dist_km, msg in alerts_to_notify:
                event_bus.publish(
                    "new_vacancy_match",
                    {
                        "alert_id": alert_id,
                        "radar_name": radar_name,
                        "vacancy_id": vac.id,
                        "title": vac.title,
                        "organization": vac.organization,
                        "category": vac.category,
                        "city": vac.city,
                        "state_uf": vac.state_uf,
                        "salary_text": vac.salary_text,
                        "distance_km": dist_km,
                        "url": vac.edital_url or vac.external_url,
                        "message": msg,
                    },
                )
                sent = await telegram_service.send_vacancy_alert(vac, radar_name=radar_name, distance_km=dist_km)
                if sent:
                    sent_alert_ids.append(alert_id)

            for r_name, cnt, sample_vacs in baseline_summaries:
                await telegram_service.send_baseline_summary(r_name, cnt, sample_vacs)

            if sent_alert_ids:
                db.query(AlertLog).filter(AlertLog.id.in_(sent_alert_ids)).update(
                    {"telegram_sent": True}, synchronize_session=False
                )

            scan_row = db.get(ScanRun, scan_id)
            if scan_row:
                scan_row.finished_at = datetime.now(timezone.utc)
                scan_row.status = "completed_with_errors" if errors else "completed"
                scan_row.sources_checked = sources_checked
                scan_row.vacancies_found = len(dedup_raw)
                scan_row.new_vacancies = len(new_vacancies)
                scan_row.alerts_triggered = len(alerts_to_notify)
                scan_row.error_message = "; ".join(errors)
            db.commit()

        summary = {
            "status": "completed_with_errors" if errors else "completed",
            "sources_checked": sources_checked,
            "vacancies_found": len(dedup_raw),
            "new_vacancies": len(new_vacancies),
            "alerts_triggered": len(alerts_to_notify),
            "errors": errors,
        }
        event_bus.publish("scan_completed", summary)
        return summary
