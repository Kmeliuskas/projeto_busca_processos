from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import AlertLog, Radar, Vacancy
from app.schemas import VacancyListResponse, VacancyOut, VacancyStatusPatch
from app.services.classifier import normalize_text
from app.services.events import event_bus
from app.services.geo import haversine_km

router = APIRouter(prefix="/api/vacancies", tags=["vacancies"])


def _to_vacancy_out(
    v: Vacancy,
    radar_map: dict[int, list[str]],
    ref_lat: Optional[float] = None,
    ref_lon: Optional[float] = None,
) -> VacancyOut:
    dist = None
    if ref_lat is not None and ref_lon is not None and v.latitude is not None and v.longitude is not None:
        dist = haversine_km(ref_lat, ref_lon, v.latitude, v.longitude)
    out = VacancyOut.model_validate(v)
    out.distance_km = dist
    out.matched_radars = radar_map.get(v.id, [])
    return out


@router.get("", response_model=VacancyListResponse)
def list_vacancies(
    q: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default="active"),
    education: Optional[str] = Query(default=None),
    min_salary: Optional[float] = Query(default=None, ge=0),
    source: Optional[str] = Query(default=None),
    scope_mode: str = Query(default="all"),
    lat: Optional[float] = Query(default=None),
    lon: Optional[float] = Query(default=None),
    uf: Optional[str] = Query(default=None),
    radius_km: float = Query(default=50.0, ge=1.0, le=5000.0),
    include_national_state: bool = Query(default=True),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=24, ge=1, le=100),
    db: Session = Depends(get_db),
):
    rows = db.query(Vacancy).order_by(desc(Vacancy.first_seen_at), desc(Vacancy.id)).all()

    # Mapear radares que deram match por vaga
    alert_rows = (
        db.query(AlertLog.vacancy_id, Radar.name)
        .join(Radar, Radar.id == AlertLog.radar_id)
        .all()
    )
    radar_map: dict[int, list[str]] = {}
    for vid, rname in alert_rows:
        radar_map.setdefault(vid, [])
        if rname not in radar_map[vid]:
            radar_map[vid].append(rname)

    norm_q = normalize_text(q or "")
    q_tokens = [t for t in norm_q.split() if len(t) > 1] if norm_q else []
    norm_cat = normalize_text(category or "")
    norm_edu = normalize_text(education or "")
    uf_list = {u.strip().upper() for u in (uf or "").split(",") if u.strip()}

    filtered: list[VacancyOut] = []
    for v in rows:
        if status == "active":
            if v.status == "ignored":
                continue
        elif status and status != "all":
            if v.status != status:
                continue

        if norm_cat and normalize_text(v.category) != norm_cat:
            continue

        if source and v.source != source:
            continue

        if norm_edu and normalize_text(v.education_level) not in (norm_edu, "todos"):
            continue

        if min_salary is not None and min_salary > 0:
            if v.salary_max is None or v.salary_max < min_salary:
                continue

        if norm_q:
            haystack = normalize_text(
                f"{v.title} {v.organization} {v.roles_text} {v.summary} {v.category} {v.city or ''} {v.state_uf or ''} {v.banca}"
            )
            if norm_q not in haystack and not (q_tokens and all(t in haystack for t in q_tokens)):
                continue

        out = _to_vacancy_out(v, radar_map, ref_lat=lat, ref_lon=lon)

        if scope_mode == "radius" and lat is not None and lon is not None:
            in_radius = (
                out.distance_km is not None
                and out.distance_km <= radius_km
                and (v.scope_type == "municipal" or include_national_state)
            )
            is_nat = include_national_state and v.scope_type == "national"
            is_state = (
                include_national_state
                and v.scope_type == "state"
                and bool(uf_list)
                and (v.state_uf or "").upper() in uf_list
            )
            if not (in_radius or is_nat or is_state):
                continue
        elif scope_mode == "states" and uf_list:
            in_state = (v.state_uf or "").upper() in uf_list
            is_nat = include_national_state and v.scope_type == "national"
            if not (in_state or is_nat):
                continue

        filtered.append(out)

    total = len(filtered)
    start = (page - 1) * page_size
    end = start + page_size
    return VacancyListResponse(
        items=filtered[start:end],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{vacancy_id}", response_model=VacancyOut)
def get_vacancy(
    vacancy_id: int,
    lat: Optional[float] = Query(default=None),
    lon: Optional[float] = Query(default=None),
    db: Session = Depends(get_db),
):
    vac = db.get(Vacancy, vacancy_id)
    if not vac:
        raise HTTPException(status_code=404, detail="Vaga não encontrada.")

    radar_names = [
        row[0]
        for row in db.query(Radar.name)
        .join(AlertLog, AlertLog.radar_id == Radar.id)
        .filter(AlertLog.vacancy_id == vacancy_id)
        .all()
    ]
    return _to_vacancy_out(vac, {vacancy_id: list(dict.fromkeys(radar_names))}, ref_lat=lat, ref_lon=lon)


@router.patch("/{vacancy_id}/status", response_model=VacancyOut)
def update_vacancy_status(
    vacancy_id: int,
    payload: VacancyStatusPatch,
    db: Session = Depends(get_db),
):
    vac = db.get(Vacancy, vacancy_id)
    if not vac:
        raise HTTPException(status_code=404, detail="Vaga não encontrada.")
    vac.status = payload.status
    db.commit()
    db.refresh(vac)
    event_bus.publish("vacancy_updated", {"vacancy_id": vac.id, "status": vac.status})
    return _to_vacancy_out(vac, {})
