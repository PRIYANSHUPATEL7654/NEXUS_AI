"""AI features that run as queued jobs."""

from typing import Any

from pydantic import BaseModel, Field

from ..models import BackgroundJob
from ..services import jobs
from .gateway import run_structured
from .provider import AIError


class CheckAnswer(BaseModel):
    total: int = Field(description="The sum of the two numbers")


def _run_check(job: BackgroundJob) -> dict[str, Any]:
    """Prove the local model works, using fixed text and no personal data."""
    try:
        answer = run_structured(
            job.user_id, "connection_check", "Add the two numbers and report their total.", "17 and 25", CheckAnswer,
        )
    except AIError as error:
        raise jobs.JobError(str(error)) from error
    if answer.total != 42:
        return {"correct": False, "message": "Local AI answered, but the answer was wrong."}
    return {"correct": True, "message": "Local AI is working."}


jobs.HANDLERS["ai_check"] = jobs.JobHandler("ai", _run_check)
