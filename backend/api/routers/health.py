"""Health check.

Reports only that this API process is serving requests.
Database, camera, and WebRTC health do not exist yet and are
not claimed here.
"""

from fastapi import APIRouter, Request

from api.config import settings

router = APIRouter(tags=["health"])


@router.get("/health")
def health(request: Request):
    app_settings = getattr(request.app.state, "settings", settings)
    return {
        "status": "ok",
        "application": app_settings.app_name,
    }
