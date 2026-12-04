from fastapi import APIRouter

from app.api.v1.phase1 import router as phase1_router

api_router = APIRouter()
api_router.include_router(phase1_router)
