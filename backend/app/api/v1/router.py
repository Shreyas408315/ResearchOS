from app.api.v1.endpoints import ai, auth, projects, research, users
from fastapi import APIRouter

router = APIRouter(prefix="/api/v1")
router.include_router(auth.router)
router.include_router(users.router)
router.include_router(projects.router)
router.include_router(ai.router)
router.include_router(research.router)
