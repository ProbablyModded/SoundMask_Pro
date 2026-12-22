from app.routes.api import router as api_router
from app.routes.calendar import router as calendar_router
from app.routes.calendar_view import router as calendar_view_router
from app.routes.dashboard import router as dashboard_router
from app.routes.lights import router as lights_router
from app.routes.logs import router as logs_router
from app.routes.settings import router as settings_router
from app.routes.sounds import router as sounds_router
from app.routes.studio_tools import router as studio_tools_router
from app.routes.updates import router as updates_router
from app.routes.welcome import router as welcome_router

__all__ = [
    "api_router",
    "calendar_router",
    "calendar_view_router",
    "dashboard_router",
    "lights_router",
    "logs_router",
    "settings_router",
    "sounds_router",
    "studio_tools_router",
    "updates_router",
    "welcome_router",
]
