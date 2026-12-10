import uvicorn

from app.config import get_settings


def main():
    cfg = get_settings()
    uvicorn.run(
        "app.main:app",
        host=cfg.HOST,
        port=cfg.PORT,
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    main()
