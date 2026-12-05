"""`python -m app` - starts the server with host / port from the settings (AGV_HOST, AGV_PORT)."""
import uvicorn

from .config import load_settings


def main() -> None:
    settings = load_settings()
    uvicorn.run("app.main:app", host=settings.host, port=settings.port, access_log=False)


if __name__ == "__main__":
    main()
