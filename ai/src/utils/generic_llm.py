"""Backward-compatible wrapper delegating all LLM calls to the centralized `llm` package."""

import logging
import os
import sys

# Ensure ai/src is importable when running generic_llm.py directly as a script.
_SRC_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from llm import (
    AllTokensExhaustedException,
    LLMRequest,
    complete_llm,
    get_llm_response,
    invoke_llm,
)

__all__ = [
    "AllTokensExhaustedException",
    "get_llm_response",
    "invoke_llm",
]


if __name__ == "__main__":
    if not logging.getLogger().handlers:
        logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(name)s - %(message)s")
    user_query = (
        " ".join(sys.argv[1:])
        if len(sys.argv) > 1
        else "Hi, who are you and what model are you based on?"
    )

    print(f"--- Sending Query --- \n{user_query}\n")
    try:
        response = complete_llm(LLMRequest(prompt=user_query))
        print(f"\n--- LLM Response ({response.provider} / {response.model}) ---")
        try:
            print(response.text)
        except UnicodeEncodeError:
            print(response.text.encode("ascii", "replace").decode("ascii"))
    except Exception as err:
        print(f"\n--- Error --- \n{err}")
