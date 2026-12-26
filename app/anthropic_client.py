
"""
Shared Anthropic client configuration for Cecilia.

Cecilia, Lakshmi and Carol use this module to access
Anthropic models through one common client.
"""

import os
from pathlib import Path

from anthropic import Anthropic
from dotenv import load_dotenv


# Locate the project root and load its environment settings.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")


# Keep one shared client instance for the application.
_anthropic_client = None


def get_model():
    """
    Return the Anthropic model configured in the project .env file.
    """

    model = os.getenv("ANTHROPIC_MODEL")

    if not model:
        raise ValueError(
            "ANTHROPIC_MODEL is missing from the .env file."
        )

    return model


def get_client():
    """
    Return the shared Anthropic client.

    The client is initialised only when first requested.
    """

    global _anthropic_client

    if _anthropic_client is None:
        api_key = os.getenv("ANTHROPIC_API_KEY")

        if not api_key:
            raise ValueError(
                "ANTHROPIC_API_KEY is missing from the .env file."
            )

        _anthropic_client = Anthropic(api_key=api_key)

    return _anthropic_client
