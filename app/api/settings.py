from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import GeoPlaceOut, SettingsOut, SettingsUpdate, TelegramTestRequest
from app.services.geo import search_places
from app.services.scheduler import scheduler_manager
from app.services.settings_store import get_effective_settings, get_settings_out, update_settings
from app.services.telegram_bot import telegram_service

router = APIRouter(prefix="/api", tags=["settings"])


@router.get("/settings", response_model=SettingsOut)
def read_settings(db: Session = Depends(get_db)):
    return get_settings_out(db)


@router.put("/settings", response_model=SettingsOut)
async def save_settings(payload: SettingsUpdate, db: Session = Depends(get_db)):
    eff = update_settings(db, payload)
    scheduler_manager.reschedule(eff["scan_interval_minutes"])
    await telegram_service.start(eff["telegram_bot_token"])
    return get_settings_out(db)


@router.post("/settings/telegram/test")
async def test_telegram(payload: TelegramTestRequest, db: Session = Depends(get_db)):
    eff = get_effective_settings(db)
    token = payload.telegram_bot_token if payload.telegram_bot_token and "..." not in payload.telegram_bot_token else eff["telegram_bot_token"]
    chat_id = payload.telegram_chat_id or eff["telegram_chat_id"]
    ok, msg, username = await telegram_service.send_test_message(token, chat_id)
    return {"ok": ok, "message": msg, "bot_username": username}


@router.get("/geo/search", response_model=list[GeoPlaceOut])
async def geo_search(
    q: str = Query(min_length=2),
    global_mode: bool = Query(default=True),
):
    return await search_places(q, include_global=global_mode, limit=10)
