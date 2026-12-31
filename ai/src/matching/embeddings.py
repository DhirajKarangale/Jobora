"""Local instruction-aware embedding engine using cached `Qwen/Qwen3-Embedding-0.6B` (1024-dim, $0 cost)."""

from __future__ import annotations

import logging
import math
import os
import threading
from typing import List, Optional, Sequence

logger = logging.getLogger(__name__)

DEFAULT_EMBEDDING_MODEL = "Qwen/Qwen3-Embedding-0.6B"
DEFAULT_EMBEDDING_DIM = 1024
_QUERY_INSTRUCTION = (
    "Instruct: Given a technical job description, retrieve the most relevant matching resume or engineering project.\n"
    "Query: "
)

_LOCK = threading.Lock()
_MODEL = None
_MODEL_NAME: str = ""
_INIT_FAILED = False


def _is_enabled() -> bool:
    if os.getenv("ENABLE_EMBEDDINGS", "true").strip().lower() in ("0", "false", "no", "off"):
        return False
    # Only the dedicated Resume Embedding Worker is permitted to load Qwen3-Embedding-0.6B
    # into GPU/RAM or run local embedding inference.
    if os.getenv("JOBORA_EMBEDDING_WORKER", "").strip().lower() not in ("1", "true", "yes", "on"):
        return False
    return True


def get_embedding_model_name() -> str:
    return os.getenv("EMBEDDING_MODEL_NAME", DEFAULT_EMBEDDING_MODEL).strip() or DEFAULT_EMBEDDING_MODEL


def _load_model():
    global _MODEL, _MODEL_NAME, _INIT_FAILED
    if not _is_enabled():
        return None
    target_name = get_embedding_model_name()
    if _MODEL is not None and _MODEL_NAME == target_name:
        return _MODEL
    if _INIT_FAILED and _MODEL_NAME == target_name:
        return None

    with _LOCK:
        if _MODEL is not None and _MODEL_NAME == target_name:
            return _MODEL
        _MODEL_NAME = target_name
        try:
            import torch
            from sentence_transformers import SentenceTransformer

            device = "cuda" if torch.cuda.is_available() else "cpu"
            load_kwargs: dict = {"device": device}
            if device == "cuda":
                load_kwargs["model_kwargs"] = {"dtype": torch.bfloat16}
            try:
                _MODEL = SentenceTransformer(target_name, local_files_only=True, **load_kwargs)
            except TypeError:
                # Older sentence_transformers / transformers expects `torch_dtype`.
                if device == "cuda":
                    load_kwargs["model_kwargs"] = {"torch_dtype": torch.bfloat16}
                _MODEL = SentenceTransformer(target_name, local_files_only=True, **load_kwargs)
            except Exception:
                _MODEL = SentenceTransformer(target_name, **load_kwargs)
            logger.info("Loaded local embedding model: %s (device=%s)", target_name, device)
            return _MODEL
        except Exception as err:
            _INIT_FAILED = True
            logger.warning("Local embedding model '%s' unavailable (%s).", target_name, err)
            return None


def embed_documents(texts: Sequence[str], *, batch_size: int = 16) -> Optional[List[List[float]]]:
    """Embed resumes/projects (documents) into L2-normalized 1024-dim vectors."""
    clean = [str(t or "")[:4000] for t in texts]
    if not clean:
        return []
    model = _load_model()
    if model is None:
        return None
    try:
        raw = model.encode(
            clean,
            batch_size=batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return [[float(x) for x in row] for row in raw]
    except Exception as err:
        logger.warning("Document embedding failed (%s).", err)
        return None


def embed_query(text: str) -> Optional[List[float]]:
    """Embed a job description query with Qwen3 retrieval instruction prefix."""
    clean = str(text or "").strip()[:4000]
    if not clean:
        return None
    model = _load_model()
    if model is None:
        return None
    try:
        formatted = f"{_QUERY_INSTRUCTION}{clean}"
        raw = model.encode([formatted], normalize_embeddings=True, show_progress_bar=False)
        return [float(x) for x in raw[0]]
    except Exception as err:
        logger.warning("Query embedding failed (%s).", err)
        return None


def embed_texts(texts: Sequence[str]) -> Optional[List[List[float]]]:
    """Alias for `embed_documents`."""
    return embed_documents(texts)


def embed_text(text: str) -> Optional[List[float]]:
    res = embed_documents([text])
    return res[0] if res else None


def cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    na = math.sqrt(sum(a * a for a in vec_a))
    nb = math.sqrt(sum(b * b for b in vec_b))
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    return max(-1.0, min(1.0, dot / (na * nb)))
