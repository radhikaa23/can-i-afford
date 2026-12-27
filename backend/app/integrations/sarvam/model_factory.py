
from functools import lru_cache

from langchain_sarvam import ChatSarvam

from app.integrations.sarvam.config import (
    SARVAM_API_KEY,
    SARVAM_MODEL,
)


@lru_cache(maxsize=1)
def get_chat_model() -> ChatSarvam:
    """
    Create and return a reusable LangChain-compatible Sarvam model.
    """
    if not SARVAM_API_KEY:
        raise ValueError("SARVAM_API_KEY is missing")

    return ChatSarvam(
        model=SARVAM_MODEL,
        api_key=SARVAM_API_KEY,
    )
