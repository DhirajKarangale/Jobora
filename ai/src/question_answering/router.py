"""FastAPI router for the Question Answering module."""

from __future__ import annotations

import hmac
import logging
import os
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from question_answering.answerer import generate_answer
from question_answering.jd_processor import process_jd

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


class ProcessJDRequest(BaseModel):
    jd_text: str = Field(min_length=1, max_length=40000)
    company: Optional[str] = Field(default=None, max_length=200)
    role: Optional[str] = Field(default=None, max_length=200)


class AnswerRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    jd_text: str = Field(default="")
    processed_jd: Optional[Dict[str, Any]] = Field(default=None)
    company: Optional[str] = Field(default=None)
    role: Optional[str] = Field(default=None)
    history: List[HistoryEntry] = Field(default_factory=list)


@router.post("/process-jd")
def process_jd_endpoint(
    body: ProcessJDRequest,
    x_internal_token: Optional[str] = Header(default=None),
):
    _verify_token(x_internal_token)
    try:
        return process_jd(
            body.jd_text,
            company=body.company,
            role=body.role,
        )
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except Exception as err:
        logger.exception("Failed to process JD for Q&A request")
        raise HTTPException(status_code=500, detail=f"Failed to process job description: {err}") from err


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
            processed_jd=body.processed_jd,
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
