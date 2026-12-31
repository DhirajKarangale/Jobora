"""FastAPI router for Profile Management Chat."""

from __future__ import annotations

import hmac
import logging
import os
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from profile_chat.agent import apply_stored_operations, process_profile_chat_message

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/profile-chat", tags=["profile-chat"])


def _verify_token(x_internal_token: Optional[str]) -> None:
    expected = os.getenv("EXTERNAL_RESUME_AUTH_TOKEN", "").strip()
    if not expected:
        return
    if not x_internal_token or not hmac.compare_digest(x_internal_token.strip(), expected):
        raise HTTPException(status_code=401, detail="Unauthorized internal request")


class ChatHistoryItem(BaseModel):
    id: Optional[str] = None
    role: str
    content: str
    metadata: Optional[Dict[str, Any]] = None


class ProfileChatMessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=6000)
    history: List[ChatHistoryItem] = Field(default_factory=list)
    created_resumes: List[Dict[str, Any]] = Field(default_factory=list)
    always_confirm: bool = False


class ProfileChatApplyRequest(BaseModel):
    operations: List[Dict[str, Any]] = Field(min_length=1)
    change_summary: Optional[str] = None
    created_resumes: List[Dict[str, Any]] = Field(default_factory=list)


@router.post("/message")
def handle_profile_chat_message(
    body: ProfileChatMessageRequest,
    x_internal_token: Optional[str] = Header(default=None),
):
    _verify_token(x_internal_token)
    try:
        return process_profile_chat_message(
            body.message,
            history=[item.model_dump() for item in body.history],
            created_resumes=body.created_resumes,
            always_confirm=body.always_confirm,
        )
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except Exception as err:
        logger.exception("Profile chat message processing failed")
        raise HTTPException(status_code=500, detail=f"Profile chat failed: {err}") from err


@router.post("/apply")
def handle_profile_chat_apply(
    body: ProfileChatApplyRequest,
    x_internal_token: Optional[str] = Header(default=None),
):
    _verify_token(x_internal_token)
    try:
        return apply_stored_operations(
            body.operations,
            summary=body.change_summary,
            created_resumes=body.created_resumes,
        )
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
    except Exception as err:
        logger.exception("Profile chat apply failed")
        raise HTTPException(status_code=500, detail=f"Failed to apply profile changes: {err}") from err
