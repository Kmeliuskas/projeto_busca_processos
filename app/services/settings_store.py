from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import AppSetting
from app.schemas import SettingsOut, SettingsUpdate


def _get_map(db: Session) -> dict[str, str]:
    rows = db.query(AppSetting).all()
    return {r.key: r.value for r in rows}


def _to_bool(val: str | None, default: bool) -> bool:
    if val is None or val == "":
        return default
    return val.strip().lower() in ("1", "true", "yes", "sim", "on")


def get_effective_settings(db: Session) -> dict:
    """Retorna as configurações efetivas combinando .env e overrides do banco."""
    env = get_settings()
    stored = _get_map(db)

    token = stored.get("telegram_bot_token")
    if token is None:
        token = env.TELEGRAM_BOT_TOKEN

    chat_id = stored.get("telegram_chat_id")
    if chat_id is None:
        chat_id = env.TELEGRAM_CHAT_ID

    interval_raw = stored.get("scan_interval_minutes")
    try:
        interval = max(1, int(interval_raw)) if interval_raw else env.SCAN_INTERVAL_MINUTES
    except ValueError:
        interval = env.SCAN_INTERVAL_MINUTES

    return {
        "telegram_bot_token": (token or "").strip(),
        "telegram_chat_id": (chat_id or "").strip(),
        "scan_interval_minutes": interval,
        "sound_enabled": _to_bool(stored.get("sound_enabled"), True),
        "browser_notifications_enabled": _to_bool(stored.get("browser_notifications_enabled"), True),
        "enable_pci": _to_bool(stored.get("enable_pci"), env.ENABLE_PCI),
        "enable_concursos_brasil": _to_bool(stored.get("enable_concursos_brasil"), env.ENABLE_CONCURSOS_BRASIL),
        "enable_querido_diario": _to_bool(stored.get("enable_querido_diario"), env.ENABLE_QUERIDO_DIARIO),
    }


def mask_token(token: str) -> str:
    if not token:
        return ""
    if len(token) <= 10:
        return "*" * len(token)
    return f"{token[:6]}...{token[-4:]}"


def get_settings_out(db: Session) -> SettingsOut:
    eff = get_effective_settings(db)
    token = eff["telegram_bot_token"]
    return SettingsOut(
        telegram_bot_token_masked=mask_token(token),
        telegram_configured=bool(token and eff["telegram_chat_id"]),
        telegram_chat_id=eff["telegram_chat_id"],
        scan_interval_minutes=eff["scan_interval_minutes"],
        sound_enabled=eff["sound_enabled"],
        browser_notifications_enabled=eff["browser_notifications_enabled"],
        enable_pci=eff["enable_pci"],
        enable_concursos_brasil=eff["enable_concursos_brasil"],
        enable_querido_diario=eff["enable_querido_diario"],
    )


def update_settings(db: Session, payload: SettingsUpdate) -> dict:
    updates: dict[str, str] = {}
    if payload.telegram_bot_token is not None:
        # Só sobrescreve se não for o valor mascarado
        if "..." not in payload.telegram_bot_token:
            updates["telegram_bot_token"] = payload.telegram_bot_token.strip()
    if payload.telegram_chat_id is not None:
        updates["telegram_chat_id"] = payload.telegram_chat_id.strip()
    if payload.scan_interval_minutes is not None:
        updates["scan_interval_minutes"] = str(payload.scan_interval_minutes)
    if payload.sound_enabled is not None:
        updates["sound_enabled"] = "true" if payload.sound_enabled else "false"
    if payload.browser_notifications_enabled is not None:
        updates["browser_notifications_enabled"] = "true" if payload.browser_notifications_enabled else "false"
    if payload.enable_pci is not None:
        updates["enable_pci"] = "true" if payload.enable_pci else "false"
    if payload.enable_concursos_brasil is not None:
        updates["enable_concursos_brasil"] = "true" if payload.enable_concursos_brasil else "false"
    if payload.enable_querido_diario is not None:
        updates["enable_querido_diario"] = "true" if payload.enable_querido_diario else "false"

    for k, v in updates.items():
        row = db.get(AppSetting, k)
        if row:
            row.value = v
        else:
            db.add(AppSetting(key=k, value=v))
    db.commit()
    return get_effective_settings(db)
