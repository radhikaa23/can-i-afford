
from functools import lru_cache

from sarvamai import SarvamAI

from app.integrations.sarvam.config import SARVAM_API_KEY


@lru_cache(maxsize=1)
def get_sarvam_client() -> SarvamAI:
    """
    Initialize and return a reusable Sarvam AI client.
    """
    return SarvamAI(
        api_subscription_key=SARVAM_API_KEY
    )
