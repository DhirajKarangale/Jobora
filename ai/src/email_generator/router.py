"""FastAPI router for the Email Generator module."""

from __future__ import annotations

import hmac
import logging
import os
from typing import Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from email_generator.generator import generate_email

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/email", tags=["email-generator"])


def _verify_token(x_internal_token: Optional[str]) -> None:
    expected = os.getenv("EXTERNAL_RESUME_AUTH_TOKEN", "").strip()
    if not expected:
        return
    if not x_internal_token or not hmac.compare_digest(x_internal_token.strip(), expected):
        raise HTTPException(status_code=401, detail="Unauthorized internal request")


class GenerateEmailRequest(BaseModel):
    raw_input: str = Field(default="", max_length=35000)
    jd_text: str = Field(default="", max_length=30000)
    company: Optional[str] = Field(default=None, max_length=200)
    role: Optional[str] = Field(default=None, max_length=200)
    recruiter_name: Optional[str] = Field(default=None, max_length=200)
    extra_details: Optional[str] = Field(default=None, max_length=5000)


@router.post("/generate")
def generate_email_endpoint(
    body: GenerateEmailRequest,
    x_internal_token: Optional[str] = Header(default=None),
):
    _verify_token(x_internal_token)
    try:
        return generate_email(
            raw_input=body.raw_input,
            jd_text=body.jd_text,
            company=body.company,
            role=body.role,
            recruiter_name=body.recruiter_name,
            extra_details=body.extra_details,
        )
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except Exception as err:
        logger.exception("Failed to generate email")
        raise HTTPException(status_code=500, detail=f"Failed to generate email: {err}") from err
