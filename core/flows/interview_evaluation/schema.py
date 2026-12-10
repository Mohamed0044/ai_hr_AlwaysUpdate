from typing import Any, Optional

from pydantic import BaseModel, Field


class InterviewEvaluationState(BaseModel):
    session_id: Optional[int] = None
    job_title: str = ""
    job_description: str = ""
    required_skills: str = ""
    screening_report: str = ""
    qa_pairs: str = ""
    evaluation_output: dict[str, Any] = Field(default_factory=dict)
