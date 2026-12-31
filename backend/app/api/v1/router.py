"""API v1 master router aggregating all DevFlow AI module routers."""

from fastapi import APIRouter

from app.api.v1 import (
    auth,
    orgs,
    projects,
    requirements,
    agile,
    ai,
    code_review,
    testing,
    bugs,
    cicd,
    releases,
    dashboard,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(orgs.router)
api_router.include_router(projects.router)
api_router.include_router(requirements.router)
api_router.include_router(agile.router)
api_router.include_router(ai.router)
api_router.include_router(code_review.router)
api_router.include_router(testing.router)
api_router.include_router(bugs.router)
api_router.include_router(cicd.router)
api_router.include_router(releases.router)
api_router.include_router(dashboard.router)
