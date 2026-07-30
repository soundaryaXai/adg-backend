from fastapi import APIRouter

from app.api.v1.endpoints import adrs, auth, drift_events, health, integrations, services

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(integrations.router)
api_router.include_router(services.router)
api_router.include_router(drift_events.router)
api_router.include_router(adrs.router)
