from fastapi import APIRouter

from app.api.v1.admin import router as admin_router
from app.api.v1.auth import router as auth_router
from app.api.v1.ml import router as ml_router
from app.api.v1.operations import router as operations_router
from app.api.v1.phase1 import router as phase1_router
from app.api.v1.phase2 import router as phase2_router
from app.api.v1.phase3 import router as phase3_router
from app.api.v1.phase4 import router as phase4_router
from app.api.v1.phase5 import router as phase5_router
from app.api.v1.phase5 import ws_router as phase5_ws_router
from app.api.v1.phase6 import router as phase6_router
from app.api.v1.phase9 import router as phase9_router
from app.api.v1.public import router as public_router
from app.api.v1.realtime import router as realtime_router
from app.api.v1.team_portal import router as team_portal_router

api_router = APIRouter()
api_router.include_router(auth_router)
api_router.include_router(admin_router)
api_router.include_router(operations_router)
api_router.include_router(team_portal_router)
api_router.include_router(public_router)
api_router.include_router(realtime_router)
api_router.include_router(phase1_router)
api_router.include_router(phase2_router)
api_router.include_router(phase3_router)
api_router.include_router(phase4_router)
api_router.include_router(phase5_router)
api_router.include_router(phase5_ws_router)
api_router.include_router(phase6_router)
api_router.include_router(phase9_router)
api_router.include_router(ml_router)
