
"""
Embedding generation for Cecilia's RAG pipeline.

Uses OpenAI text-embedding-3-small to generate 1536-dimensional
vectors for document passages.

Features:
- Reuses a single OpenAI client.
- Supports batch embedding generation.
- Preserves the original input order.
- Handles empty passages without sending them to the API.
- Validates the returned embedding dimensions.
"""

import os
from functools import lru_cache
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from openai import OpenAI


# Load environment variables from the project root.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


# Embedding model configuration.
EMBEDDING_MODEL = "text-embedding-3-small"
EMBEDDING_DIMENSIONS = 1536

# Number of passages sent in each API request.
DEFAULT_BATCH_SIZE = 100


@lru_cache(maxsize=1)
def get_embedding_client() -> OpenAI:
    """
    Return a reusable OpenAI client.

    The client is created only once and reused for subsequent calls.
    """

    api_key = os.getenv("OPENAI_API_KEY")

    if not api_key:
        raise ValueError(
            "OPENAI_API_KEY is missing. "
            "Please configure it in the project .env file."
        )

    return OpenAI(api_key=api_key)


def embed_texts(
    texts: list[str],
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> list[Optional[list[float]]]:
    """
    Generate embeddings for multiple text passages.

    Empty or whitespace-only passages receive None in the output.
    This preserves the original position of every input passage.

    Args:
        texts: List of text passages.
        batch_size: Maximum number of passages per API request.

    Returns:
        A list containing 1536-dimensional vectors or None
        for empty passages, in the original input order.
    """

    if batch_size < 1:
        raise ValueError("batch_size must be at least 1.")

    if not texts:
        return []

    # Prepare an output list with the same length as the input.
    embeddings: list[Optional[list[float]]] = [None] * len(texts)

    # Keep track of valid passages and their original positions.
    valid_items = [
        (index, text.strip())
        for index, text in enumerate(texts)
        if isinstance(text, str) and text.strip()
    ]

    # No API request is needed if every passage is empty.
    if not valid_items:
        return embeddings

    client = get_embedding_client()

    # Process valid passages in batches.
    for start in range(0, len(valid_items), batch_size):
        batch = valid_items[start:start + batch_size]

        batch_texts = [text for _, text in batch]

        response = client.embeddings.create(
            model=EMBEDDING_MODEL,
            input=batch_texts,
            dimensions=EMBEDDING_DIMENSIONS,
        )

        # Restore embeddings to their original input positions.
        for result in response.data:
            original_index = batch[result.index][0]
            vector = result.embedding

            if len(vector) != EMBEDDING_DIMENSIONS:
                raise ValueError(
                    "Unexpected embedding dimensions. "
                    f"Expected {EMBEDDING_DIMENSIONS}, "
                    f"received {len(vector)}."
                )

            embeddings[original_index] = vector

    return embeddings


def embed_text(text: str) -> Optional[list[float]]:
    """
    Generate an embedding for a single text passage.

    This convenience function uses the same batch implementation.
    """

    return embed_texts([text])[0]
