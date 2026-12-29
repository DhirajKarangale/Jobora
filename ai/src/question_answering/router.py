"""FastAPI router for the Question Answering module."""

from __future__ import annotations

import hmac
import logging
import os
from typing import List, Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from question_answering.answerer import generate_answer

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/qa", tags=["question-answering"])


def _verify_token(x_internal_token: Optional[str]) -> None:
    expected = os.getenv("EXTERNAL_RESUME_AUTH_TOKEN", "").strip()
    if not expected:
        return
    if not x_internal_token or not hmac.compare_digest(x_internal_token.strip(), expected):
        raise HTTPException(status_code=401, detail="Unauthorized internal request")


class HistoryEntry(BaseModel):
    question: str
    answer: str


class AnswerRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    jd_text: str = Field(default="")
    company: Optional[str] = Field(default=None)
    role: Optional[str] = Field(default=None)
    history: List[HistoryEntry] = Field(default_factory=list)


@router.post("/answer")
def answer_question(
    body: AnswerRequest,
    x_internal_token: Optional[str] = Header(default=None),
):
    _verify_token(x_internal_token)
    try:
        result = generate_answer(
            body.question,
            jd_text=body.jd_text,
            company=body.company,
            role=body.role,
            history=[item.model_dump() for item in body.history],
        )
        return result
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except Exception as err:
        logger.exception("Failed to generate answer for Q&A request")
        raise HTTPException(status_code=500, detail=f"Failed to generate answer: {err}") from err
