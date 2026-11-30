from fastapi import FastAPI

from infer.config import get_settings
from infer.database import check_database

settings = get_settings()
app = FastAPI(title=settings.app_name, version="0.1.0")


@app.get("/health")
def health() -> dict[str, str]:
    database_status = "ok" if check_database() else "unavailable"
    overall_status = "ok" if database_status == "ok" else "degraded"
    return {"status": overall_status, "database": database_status}


@app.get("/")
def root() -> dict[str, str]:
    return {"service": settings.app_name, "status": "running"}
