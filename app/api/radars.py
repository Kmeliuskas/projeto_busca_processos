from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import AlertLog, Radar, Vacancy
from app.schemas import RadarCreate, RadarOut, RadarUpdate, VacancyOut
from app.services.scanner import evaluate_radar_baseline

router = APIRouter(prefix="/api/radars", tags=["radars"])


def _radar_to_out(db: Session, r: Radar) -> RadarOut:
    cnt = db.query(func.count(AlertLog.id)).filter(AlertLog.radar_id == r.id).scalar() or 0
    out = RadarOut.model_validate(r)
    out.match_count = cnt
    return out


@router.get("", response_model=list[RadarOut])
def list_radars(db: Session = Depends(get_db)):
    radars = db.query(Radar).order_by(desc(Radar.id)).all()
    return [_radar_to_out(db, r) for r in radars]


@router.post("", response_model=RadarOut, status_code=201)
async def create_radar(payload: RadarCreate, db: Session = Depends(get_db)):
    radar = Radar(
        name=payload.name.strip(),
        active=payload.active,
        keywords=[k.strip() for k in payload.keywords if k.strip()],
        categories=payload.categories,
        education_levels=payload.education_levels,
        min_salary=payload.min_salary,
        scope_mode=payload.scope_mode,
        center_label=payload.center_label.strip(),
        center_lat=payload.center_lat,
        center_lon=payload.center_lon,
        center_uf=payload.center_uf.upper() if payload.center_uf else None,
        radius_km=payload.radius_km,
        include_national_state=payload.include_national_state,
        target_states=[s.upper() for s in payload.target_states if s],
        baseline_completed=False,
    )
    db.add(radar)
    db.commit()
    db.refresh(radar)

    await evaluate_radar_baseline(db, radar, send_telegram=True)
    db.refresh(radar)
    return _radar_to_out(db, radar)


@router.put("/{radar_id}", response_model=RadarOut)
async def update_radar(radar_id: int, payload: RadarUpdate, db: Session = Depends(get_db)):
    radar = db.get(Radar, radar_id)
    if not radar:
        raise HTTPException(status_code=404, detail="Radar não encontrado.")

    radar.name = payload.name.strip()
    radar.active = payload.active
    radar.keywords = [k.strip() for k in payload.keywords if k.strip()]
    radar.categories = payload.categories
    radar.education_levels = payload.education_levels
    radar.min_salary = payload.min_salary
    radar.scope_mode = payload.scope_mode
    radar.center_label = payload.center_label.strip()
    radar.center_lat = payload.center_lat
    radar.center_lon = payload.center_lon
    radar.center_uf = payload.center_uf.upper() if payload.center_uf else None
    radar.radius_km = payload.radius_km
    radar.include_national_state = payload.include_national_state
    radar.target_states = [s.upper() for s in payload.target_states if s]
    radar.baseline_completed = False

    # Recalcular matches de baseline para refletir os novos critérios
    db.query(AlertLog).filter(AlertLog.radar_id == radar.id).delete()
    db.commit()

    await evaluate_radar_baseline(db, radar, send_telegram=False)
    db.refresh(radar)
    return _radar_to_out(db, radar)


@router.delete("/{radar_id}")
def delete_radar(radar_id: int, db: Session = Depends(get_db)):
    radar = db.get(Radar, radar_id)
    if not radar:
        raise HTTPException(status_code=404, detail="Radar não encontrado.")
    db.delete(radar)
    db.commit()
    return {"deleted": True, "id": radar_id}


@router.post("/{radar_id}/toggle", response_model=RadarOut)
async def toggle_radar(radar_id: int, db: Session = Depends(get_db)):
    radar = db.get(Radar, radar_id)
    if not radar:
        raise HTTPException(status_code=404, detail="Radar não encontrado.")
    radar.active = not radar.active
    db.commit()
    if radar.active and not radar.baseline_completed:
        await evaluate_radar_baseline(db, radar, send_telegram=True)
    db.refresh(radar)
    return _radar_to_out(db, radar)


@router.get("/{radar_id}/matches", response_model=list[VacancyOut])
def get_radar_matches(radar_id: int, db: Session = Depends(get_db)):
    radar = db.get(Radar, radar_id)
    if not radar:
        raise HTTPException(status_code=404, detail="Radar não encontrado.")

    rows = (
        db.query(Vacancy, AlertLog.distance_km)
        .join(AlertLog, AlertLog.vacancy_id == Vacancy.id)
        .filter(AlertLog.radar_id == radar_id, Vacancy.status != "ignored")
        .order_by(desc(AlertLog.created_at), desc(Vacancy.first_seen_at))
        .limit(100)
        .all()
    )
    out_list: list[VacancyOut] = []
    for vac, dist in rows:
        item = VacancyOut.model_validate(vac)
        item.distance_km = dist
        item.matched_radars = [radar.name]
        out_list.append(item)
    return out_list
