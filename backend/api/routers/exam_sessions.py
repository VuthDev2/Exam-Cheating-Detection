"""Exam session management routes facade.

Delegates to focused sub-routers under ``api.routers.exam_session`` while
preserving module-level symbols expected by tests.
"""

from fastapi import APIRouter

from api.dependencies import get_session_factory
from api.routers.exam_session import (
    attempts_grading,
    crud_lifecycle,
    participants_supervisors,
)

router = APIRouter(tags=["exam-sessions"])
router.include_router(crud_lifecycle.router)
router.include_router(participants_supervisors.router)
router.include_router(attempts_grading.router)

__all__ = ["router", "get_session_factory"]
