"""API route exports."""

from backend.api.routes.auth import router as auth_router
from backend.api.routes.cleaning import router as cleaning_router
from backend.api.routes.data_sources import router as data_sources_router
from backend.api.routes.health import router as health_router
from backend.api.routes.monitor import router as monitor_router
from backend.api.routes.rules import router as rules_router

__all__ = ["auth_router", "cleaning_router", "data_sources_router", "health_router", "monitor_router", "rules_router"]
