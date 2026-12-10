import asyncio
import base64
from contextlib import asynccontextmanager
import logging
from pathlib import Path
import secrets

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.monitor import router as monitor_router
from app.api.radars import router as radars_router
from app.api.settings import router as settings_router
from app.api.vacancies import router as vacancies_router
from app.config import get_settings
from app.database import SessionLocal, init_db
from app.services.scanner import run_scan
from app.services.scheduler import scheduler_manager
from app.services.settings_store import get_effective_settings
from app.services.telegram_bot import telegram_service

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).resolve().parent / "static"


async def _initial_scan_after_boot():
    await asyncio.sleep(3)
    try:
        await run_scan(trigger="startup")
    except Exception as exc:
        logger.warning("Erro na varredura inicial: %s", exc)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    with SessionLocal() as db:
        eff = get_effective_settings(db)

    scheduler_manager.start(eff["scan_interval_minutes"])
    await telegram_service.start(eff["telegram_bot_token"])
    startup_task = asyncio.create_task(_initial_scan_after_boot())

    try:
        yield
    finally:
        startup_task.cancel()
        scheduler_manager.shutdown()
        await telegram_service.stop()


def create_app(enable_lifespan: bool = True) -> FastAPI:
    cfg = get_settings()
    application = FastAPI(
        title=cfg.APP_NAME,
        description="Painel ao vivo e robô para busca e monitoramento de concursos e processos seletivos.",
        version="1.0.0",
        lifespan=lifespan if enable_lifespan else None,
    )
    application.include_router(vacancies_router)
    application.include_router(radars_router)
    application.include_router(monitor_router)
    application.include_router(settings_router)

    @application.middleware("http")
    async def optional_basic_auth(request: Request, call_next):
        current_cfg = get_settings()
        if not current_cfg.PANEL_PASSWORD or request.url.path == "/api/health":
            return await call_next(request)

        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Basic "):
            try:
                decoded = base64.b64decode(auth_header.split(" ", 1)[1]).decode("utf-8")
                username, password = decoded.split(":", 1)
                user_ok = secrets.compare_digest(username, current_cfg.PANEL_USER)
                pass_ok = secrets.compare_digest(password, current_cfg.PANEL_PASSWORD)
                if user_ok and pass_ok:
                    return await call_next(request)
            except Exception:
                pass

        return JSONResponse(
            status_code=401,
            content={"detail": "Autenticação necessária."},
            headers={"WWW-Authenticate": 'Basic realm="RadarConcursos"'},
        )

    @application.get("/api/health", tags=["monitor"])
    def healthcheck():
        return {"status": "ok"}

    if STATIC_DIR.exists():
        application.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @application.get("/", include_in_schema=False)
    def serve_dashboard():
        index_path = STATIC_DIR / "index.html"
        if index_path.exists():
            return FileResponse(str(index_path))
        return {"app": cfg.APP_NAME, "status": "ok"}

    return application


app = create_app()
