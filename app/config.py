from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
ASSETS_DIR = Path(__file__).resolve().parent / "assets"


class Settings(BaseSettings):
    """Configurações da aplicação carregadas via variáveis de ambiente ou .env."""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "RadarConcursos"
    HOST: str = "127.0.0.1"
    PORT: int = 8000
    DATABASE_URL: str = f"sqlite:///{(DATA_DIR / 'radar_concursos.db').as_posix()}"

    SCAN_INTERVAL_MINUTES: int = 15
    TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_CHAT_ID: str = ""

    ENABLE_PCI: bool = True
    ENABLE_CONCURSOS_BRASIL: bool = True
    ENABLE_QUERIDO_DIARIO: bool = True

    PANEL_USER: str = "admin"
    PANEL_PASSWORD: str = ""

    MUNICIPIOS_FILE: Path = ASSETS_DIR / "municipios_br.json"


@lru_cache
def get_settings() -> Settings:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return Settings()
