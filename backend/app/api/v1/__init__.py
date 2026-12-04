from fastapi import APIRouter

from app.api.v1.phase1 import router as phase1_router
from app.api.v1.phase2 import router as phase2_router
from app.api.v1.phase3 import router as phase3_router
from app.api.v1.phase4 import router as phase4_router
from app.api.v1.phase5 import router as phase5_router
from app.api.v1.phase6 import router as phase6_router
from app.api.v1.phase9 import router as phase9_router

api_router = APIRouter()
api_router.include_router(phase1_router)
api_router.include_router(phase2_router)
api_router.include_router(phase3_router)
api_router.include_router(phase4_router)
api_router.include_router(phase5_router)
api_router.include_router(phase6_router)
api_router.include_router(phase9_router)
