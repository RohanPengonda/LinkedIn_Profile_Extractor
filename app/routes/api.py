from fastapi import APIRouter
from app.controllers import health_controller, profile_controller, ui_controller

api_router = APIRouter()

api_router.include_router(ui_controller.router, tags=["Web UI"])
api_router.include_router(health_controller.router, tags=["Health"])
api_router.include_router(profile_controller.router, tags=["Profile Resolution"])
