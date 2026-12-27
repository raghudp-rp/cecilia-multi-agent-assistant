
"""
Database repository for Cecilia's RAG pipeline.

Responsibilities:
- Register policy documents.
- Create sequential document versions.
- Store parent and child chunks with embeddings.
- Mark ingestion completed only after successful storage.

Approval and activation are deliberately separate operations.
"""

from uuid import UUID

from psycopg.types.json import Jsonb

from app.billing.db import get_connection
from app.rag.embeddings import (
    EMBEDDING_DIMENSIONS,
    EMBEDDING_MODEL,
)


def create_document(
    document_name: str,
    document_type: str,
    description: str | None = None,
    department: str | None = None,
) -> UUID:
    """Register a new document and return its document_id."""

    if not document_name.strip():
        raise ValueError("document_name cannot be empty.")

    if not document_type.strip():
        raise ValueError("document_type cannot be empty.")

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO rag_documents (
                    document_name, document_type,
                    description, department
                )
                VALUES (%s, %s, %s, %s)
                RETURNING document_id;
                """,
                (
                    document_name.strip(),
                    document_type.strip(),
                    description,
                    department,
                ),
            )
            document_id = cur.fetchone()[0]

    return document_id


def create_document_version(
    document_id: UUID,
    file_name: str,
    file_type: str,
    file_checksum: str | None = None,
    source_uri: str | None = None,
    metadata: dict | None = None,
) -> UUID:
    """Create the next sequential, pending document version."""

    if not file_name.strip():
        raise ValueError("file_name cannot be empty.")

    if not file_type.strip():
        raise ValueError("file_type cannot be empty.")

    with get_connection() as conn:
        with conn.cursor() as cur:

            # Lock the document while assigning its version number.
            cur.execute(
                """
                SELECT document_id
                FROM rag_documents
                WHERE document_id = %s
                FOR UPDATE;
                """,
                (document_id,),
            )

            if cur.fetchone() is None:
                raise ValueError(
                    f"Document not found: {document_id}"
                )

            cur.execute(
                """
                SELECT COALESCE(MAX(version_number), 0) + 1
                FROM rag_document_versions
                WHERE document_id = %s;
                """,
                (document_id,),
            )

            version_number = cur.fetchone()[0]

            cur.execute(
                """
                INSERT INTO rag_document_versions (
                    document_id, version_number,
                    file_name, file_type, file_checksum,
                    source_uri, ingestion_status,
                    approval_status, is_active,
                    embedding_model, embedding_dimensions,
                    metadata
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s,
                    'pending', 'pending', FALSE,
                    %s, %s, %s
                )
                RETURNING version_id;
                """,
                (
                    document_id,
                    version_number,
                    file_name.strip(),
                    file_type.strip(),
                    file_checksum,
                    source_uri,
                    EMBEDDING_MODEL,
                    EMBEDDING_DIMENSIONS,
                    Jsonb(metadata or {}),
                ),
            )

            version_id = cur.fetchone()[0]

    return version_id


def _vector_to_sql(vector: list[float]) -> str:
    """Convert a numeric embedding into pgvector text format."""

    if len(vector) != EMBEDDING_DIMENSIONS:
        raise ValueError(
            f"Expected {EMBEDDING_DIMENSIONS} dimensions, "
            f"received {len(vector)}."
        )

    return "[" + ",".join(
        str(float(value)) for value in vector
    ) + "]"


def _page_numbers(chunk: dict) -> list[int]:
    """Return distinct page numbers associated with a chunk."""

    pages = chunk.get("page_numbers") or []

    if not pages and chunk.get("page_number") is not None:
        pages = [chunk["page_number"]]

    return sorted(set(pages))


def store_chunks(
    version_id: UUID,
    parents: list[dict],
    children: list[dict],
    embeddings: list[list[float] | None],
) -> dict:
    """
    Store parent chunks, child chunks and embeddings atomically.

    Temporary parent IDs are mapped to database-generated UUIDs.
    The version becomes completed only after all inserts succeed.
    """

    if not parents:
        raise ValueError("No parent chunks were supplied.")

    if not children:
        raise ValueError("No child chunks were supplied.")

    if len(children) != len(embeddings):
        raise ValueError(
            "The number of embeddings must match "
            "the number of child chunks."
        )

    if any(embedding is None for embedding in embeddings):
        raise ValueError(
            "One or more child chunks have no embedding."
        )

    # Validate all vectors before opening the transaction.
    vectors = [
        _vector_to_sql(embedding)
        for embedding in embeddings
    ]

    parent_id_map = {}

    with get_connection() as conn:
        with conn.cursor() as cur:

            # Lock and validate the target version.
            cur.execute(
                """
                SELECT ingestion_status
                FROM rag_document_versions
                WHERE version_id = %s
                FOR UPDATE;
                """,
                (version_id,),
            )

            version = cur.fetchone()

            if version is None:
                raise ValueError(
                    f"Document version not found: {version_id}"
                )

            if version[0] == "completed":
                raise ValueError(
                    "This document version has already been ingested."
                )

            # Insert parent chunks.
            for parent_index, parent in enumerate(parents, start=1):

                temporary_id = parent.get("parent_id")

                if not temporary_id:
                    raise ValueError(
                        "A parent chunk is missing its temporary ID."
                    )

                content = parent.get("content", "")

                if not content.strip():
                    raise ValueError(
                        f"Parent chunk {temporary_id} is empty."
                    )

                pages = _page_numbers(parent)
                metadata = dict(parent.get("metadata") or {})

                metadata.update({
                    "source_file": parent.get("source_file"),
                    "file_type": parent.get("file_type"),
                    "page_numbers": pages,
                    "source_sequence_start":
                        parent.get("source_sequence_start"),
                    "source_sequence_end":
                        parent.get("source_sequence_end"),
                })

                cur.execute(
                    """
                    INSERT INTO rag_parent_chunks (
                        version_id, parent_sequence,
                        section_title, section_path,
                        content, page_start, page_end, metadata
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING parent_chunk_id;
                    """,
                    (
                        version_id,
                        parent_index,
                        parent.get("section_title"),
                        parent.get("section_path"),
                        content,
                        min(pages) if pages else None,
                        max(pages) if pages else None,
                        Jsonb(metadata),
                    ),
                )

                parent_id_map[temporary_id] = cur.fetchone()[0]

            # Insert child chunks and their embeddings.
            child_sequences = {}

            for index, child in enumerate(children):

                temporary_parent_id = child.get("parent_id")
                database_parent_id = parent_id_map.get(
                    temporary_parent_id
                )

                if database_parent_id is None:
                    raise ValueError(
                        "Child chunk references an unknown parent: "
                        f"{temporary_parent_id}"
                    )

                content = child.get("content", "")

                if not content.strip():
                    raise ValueError(
                        f"Child chunk {index + 1} is empty."
                    )

                child_metadata = dict(child.get("metadata") or {})

                # Child sequence is stored in metadata by chunking.py.
                child_sequence = (
                    child.get("child_sequence")
                    or child_metadata.get("child_sequence")
                )

                if child_sequence is None:
                    child_sequences[temporary_parent_id] = (
                        child_sequences.get(temporary_parent_id, 0) + 1
                    )
                    child_sequence = child_sequences[temporary_parent_id]

                token_count = (
                    child.get("token_count")
                    or child_metadata.get("approx_tokens")
                )

                metadata = dict(child_metadata)
                metadata.update({
                    "source_file": child.get("source_file"),
                    "file_type": child.get("file_type"),
                    "section_title": child.get("section_title"),
                    "page_numbers": _page_numbers(child),
                })

                cur.execute(
                    """
                    INSERT INTO rag_child_chunks (
                        parent_chunk_id, child_sequence,
                        content, token_count, embedding,
                        embedding_model, page_number, metadata
                    )
                    VALUES (
                        %s, %s, %s, %s,
                        %s::vector, %s, %s, %s
                    );
                    """,
                    (
                        database_parent_id,
                        child_sequence,
                        content,
                        token_count,
                        vectors[index],
                        EMBEDDING_MODEL,
                        child.get("page_number"),
                        Jsonb(metadata),
                    ),
                )

            # Update ingestion status after all inserts succeed.
            cur.execute(
                """
                UPDATE rag_document_versions
                SET
                    ingestion_status = 'completed',
                    total_parent_chunks = %s,
                    total_child_chunks = %s,
                    ingested_at = NOW()
                WHERE version_id = %s;
                """,
                (
                    len(parents),
                    len(children),
                    version_id,
                ),
            )

    return {
        "version_id": str(version_id),
        "parent_chunks_stored": len(parents),
        "child_chunks_stored": len(children),
        "embedding_model": EMBEDDING_MODEL,
        "embedding_dimensions": EMBEDDING_DIMENSIONS,
        "ingestion_status": "completed",
    }
