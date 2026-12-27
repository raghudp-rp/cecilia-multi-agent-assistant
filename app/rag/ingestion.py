
"""
End-to-end document ingestion orchestration for Cecilia.

Coordinates:
1. File checksum calculation.
2. Document identification or registration.
3. Duplicate ingestion detection.
4. Document extraction.
5. Parent-child chunking.
6. Embedding generation.
7. PostgreSQL persistence.

Approval and activation remain separate governance operations.
"""

import hashlib
from pathlib import Path
from typing import Any

from app.billing.db import get_connection
from app.rag.document_loader import extract_document
from app.rag.chunking import chunk_document
from app.rag.embeddings import embed_texts
from app.rag.repository import (
    create_document,
    create_document_version,
    store_chunks,
)


def calculate_checksum(file_path: Path) -> str:
    """Calculate the SHA-256 checksum of a document."""

    sha256 = hashlib.sha256()

    with file_path.open("rb") as file:
        # Read in blocks to avoid loading large files into memory.
        for block in iter(lambda: file.read(1024 * 1024), b""):
            sha256.update(block)

    return sha256.hexdigest()


def find_existing_document(
    document_name: str,
    document_type: str,
    department: str | None,
) -> Any | None:
    """Find an existing document using its identifying details."""

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT document_id
                FROM rag_documents
                WHERE document_name = %s
                  AND document_type = %s
                  AND department IS NOT DISTINCT FROM %s
                ORDER BY created_at
                LIMIT 1;
                """,
                (document_name, document_type, department),
            )

            result = cur.fetchone()

    return result[0] if result else None


def find_existing_version(
    document_id: Any,
    file_checksum: str,
) -> Any | None:
    """Check whether this exact file has already been ingested."""

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT version_id, version_number, ingestion_status
                FROM rag_document_versions
                WHERE document_id = %s
                  AND file_checksum = %s
                ORDER BY version_number DESC
                LIMIT 1;
                """,
                (document_id, file_checksum),
            )

            result = cur.fetchone()

    return result


def update_ingestion_status(
    version_id: Any,
    status: str,
) -> None:
    """Update the ingestion status of a document version."""

    if status not in {"processing", "failed"}:
        raise ValueError(f"Unsupported status: {status}")

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE rag_document_versions
                SET ingestion_status = %s
                WHERE version_id = %s;
                """,
                (status, version_id),
            )


def ingest_document(
    file_path: str | Path,
    document_name: str | None = None,
    document_type: str = "policy",
    description: str | None = None,
    department: str | None = None,
    document_id: Any | None = None,
) -> dict:
    """
    Execute the complete document ingestion pipeline.

    Pass document_id when adding a new version to an existing
    document. Otherwise, the document is identified by its name,
    type and department, or registered if it does not exist.

    An identical file checksum is not ingested again.
    """

    path = Path(file_path)

    if not path.is_file():
        raise FileNotFoundError(
            f"Document file not found: {path}"
        )

    if path.suffix.lower() not in {".pdf", ".docx"}:
        raise ValueError(
            "Only digitally generated PDF and DOCX files are supported."
        )

    # Use the filename as the document name when none is supplied.
    document_name = document_name or path.stem

    if not document_name.strip():
        raise ValueError("document_name cannot be empty.")

    # Calculate the checksum before processing the document.
    file_checksum = calculate_checksum(path)

    # Identify the existing document or use the supplied ID.
    if document_id is None:
        document_id = find_existing_document(
            document_name,
            document_type,
            department,
        )

    # Prevent the same file from being ingested more than once.
    if document_id is not None:
        existing_version = find_existing_version(
            document_id,
            file_checksum,
        )

        if existing_version is not None:
            existing_id, version_number, status = existing_version

            return {
                "result": "duplicate_skipped",
                "message": "This exact file has already been registered.",
                "document_id": str(document_id),
                "version_id": str(existing_id),
                "version_number": version_number,
                "ingestion_status": status,
            }

    # Extract the source document.
    blocks = extract_document(path)

    if not blocks:
        raise ValueError("No extractable content was found.")

    # Create parent and child chunks.
    chunks = chunk_document(blocks)
    parents = chunks["parents"]
    children = chunks["children"]

    if not parents or not children:
        raise ValueError("Document processing produced no chunks.")

    # Generate embeddings for all child chunks.
    embeddings = embed_texts([
        child["content"] for child in children
    ])

    if any(embedding is None for embedding in embeddings):
        raise ValueError(
            "Embedding generation returned an empty vector."
        )

    # Register a new document if no matching record exists.
    if document_id is None:
        document_id = create_document(
            document_name=document_name,
            document_type=document_type,
            description=description,
            department=department,
        )

    # Register the next document version.
    version_id = create_document_version(
        document_id=document_id,
        file_name=path.name,
        file_type=path.suffix.lower().lstrip("."),
        file_checksum=file_checksum,
        source_uri=str(path),
        metadata={
            "source_path": str(path),
            "parent_chunk_count": len(parents),
            "child_chunk_count": len(children),
        },
    )

    try:
        # Mark the version as processing before database storage.
        update_ingestion_status(version_id, "processing")

        # Store chunks and embeddings in one database transaction.
        result = store_chunks(
            version_id=version_id,
            parents=parents,
            children=children,
            embeddings=embeddings,
        )

    except Exception:
        # Record a failed ingestion while preserving the original error.
        try:
            update_ingestion_status(version_id, "failed")
        except Exception:
            pass

        raise

    return {
        "result": "success",
        "document_id": str(document_id),
        "version_id": str(version_id),
        "file_name": path.name,
        "file_checksum": file_checksum,
        "blocks_extracted": len(blocks),
        **result,
    }
