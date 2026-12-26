
"""
OpenAI client configuration for Cecilia's specialist agents.
Loads credentials and model settings from the project environment.
"""

import os
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI


# Load environment settings from the project root.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


class OpenAIModelClient:
    """Provides a configured OpenAI API client."""

    def __init__(self):
        # Read configuration without exposing the API key.
        self.api_key = os.getenv("OPENAI_API_KEY")
        self.model = os.getenv("OPENAI_MODEL", "gpt-5.6-luna")

        if not self.api_key:
            raise ValueError(
                "OPENAI_API_KEY is missing from the environment."
            )

        # Initialise the official OpenAI client.
        self.client = OpenAI(api_key=self.api_key)

    def get_client(self):
        """Return the configured API client."""
        return self.client

    def get_model(self):
        """Return the configured model identifier."""
        return self.model
