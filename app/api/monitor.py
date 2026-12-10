import asyncio
from typing import Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.connectors.registry import registry
from app.database import get_db
from app.models import AlertLog, Radar, ScanRun, Vacancy
from app.schemas import AlertOut, ConnectorStatusOut, MonitorStatusOut, ScanRunOut
from app.services.events import event_bus
from app.services.scanner import run_scan, scan_lock
from app.services.scheduler import scheduler_manager
from app.services.settings_store import get_effective_settings
from app.services.telegram_bot import telegram_service

router = APIRouter(prefix="/api", tags=["monitor"])


@router.get("/events")
async def sse_events():
    """Stream SSE ao vivo para o painel receber alertas e atualizações em tempo real."""
    queue = event_bus.subscribe()

    async def event_generator():
        try:
            yield event_bus.format_sse({"event": "connected", "data": {"live": True}})
            while True:
                try:
                    payload = await asyncio.wait_for(queue.get(), timeout=20.0)
                    yield event_bus.format_sse(payload)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        except asyncio.CancelledError:
            pass
        finally:
            event_bus.unsubscribe(queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/scan")
async def trigger_scan():
    """Dispara uma varredura imediata em segundo plano."""
    if scan_lock.locked():
        return {"started": False, "message": "Uma varredura já está em andamento."}
    asyncio.create_task(run_scan(trigger="manual"))
    return {"started": True, "message": "Varredura ao vivo iniciada."}


@router.get("/status", response_model=MonitorStatusOut)
def get_monitor_status(db: Session = Depends(get_db)):
    eff = get_effective_settings(db)
    enabled_ids = {c.id for c in registry.get_enabled(eff)}
    connectors = [
        ConnectorStatusOut(
            id=c.id,
            name=c.name,
            region=c.region,
            description=c.description,
            enabled=c.id in enabled_ids,
        )
        for c in registry.all()
    ]
    recent_scans = [
        ScanRunOut.model_validate(s)
        for s in db.query(ScanRun).order_by(desc(ScanRun.id)).limit(8).all()
    ]
    return MonitorStatusOut(
        is_scanning=scan_lock.locked(),
        total_vacancies=db.query(Vacancy).count(),
        active_radars=db.query(Radar).filter(Radar.active.is_(True)).count(),
        total_alerts=db.query(AlertLog).count(),
        scan_interval_minutes=eff["scan_interval_minutes"],
        next_scan_at=scheduler_manager.next_run_at(),
        telegram_running=telegram_service.is_running,
        telegram_bot_username=telegram_service.bot_username,
        connectors=connectors,
        recent_scans=recent_scans,
    )


@router.get("/alerts", response_model=list[AlertOut])
def list_alerts(
    limit: int = Query(default=60, ge=1, le=200),
    radar_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
):
    q = (
        db.query(AlertLog, Radar, Vacancy)
        .join(Radar, Radar.id == AlertLog.radar_id)
        .join(Vacancy, Vacancy.id == AlertLog.vacancy_id)
    )
    if radar_id is not None:
        q = q.filter(AlertLog.radar_id == radar_id)

    rows = q.order_by(desc(AlertLog.created_at), desc(AlertLog.id)).limit(limit).all()
    return [
        AlertOut(
            id=a.id,
            radar_id=r.id,
            radar_name=r.name,
            vacancy_id=v.id,
            vacancy_title=v.title,
            vacancy_organization=v.organization,
            vacancy_category=v.category,
            vacancy_city=v.city,
            vacancy_uf=v.state_uf,
            vacancy_salary_text=v.salary_text,
            vacancy_url=v.edital_url or v.external_url,
            message=a.message,
            distance_km=a.distance_km,
            telegram_sent=a.telegram_sent,
            is_baseline=a.is_baseline,
            created_at=a.created_at,
        )
        for a, r, v in rows
    ]
