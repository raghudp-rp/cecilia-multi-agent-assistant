
"""
Semantic retrieval service for Cecilia's RAG pipeline.

Responsibilities:
1. Generate an embedding for the user's question.
2. Search eligible child chunks using pgvector cosine similarity.
3. Retrieve the corresponding parent chunks for richer context.
4. Return source and document metadata for attribution.

This module is independent of Carol. Carol will call
retrieve_context() and use the returned context to formulate answers.
"""

from typing import Any

from app.billing.db import get_connection
from app.rag.embeddings import (
    EMBEDDING_DIMENSIONS,
    EMBEDDING_MODEL,
    embed_text,
)


def _vector_to_sql(vector: list[float]) -> str:
    """Convert an embedding into pgvector's text representation."""

    if len(vector) != EMBEDDING_DIMENSIONS:
        raise ValueError(
            f"Expected {EMBEDDING_DIMENSIONS} dimensions, "
            f"received {len(vector)}."
        )

    return "[" + ",".join(
        str(float(value)) for value in vector
    ) + "]"


def retrieve_context(
    query: str,
    top_k: int = 5,
    department: str | None = None,
    document_type: str | None = None,
) -> list[dict[str, Any]]:
    """
    Retrieve the most relevant parent sections for a question.

    The question is embedded using the same model used during
    document ingestion. Child chunks are ranked by cosine similarity.

    Each parent section is returned only once, using its best-matching
    child chunk as the relevance signal.

    Only active, approved and successfully ingested content is eligible.

    Args:
        query: User's natural-language question.
        top_k: Maximum number of parent sections to return.
        department: Optional department filter.
        document_type: Optional document type filter.

    Returns:
        A list of dictionaries containing parent context,
        matched child content, relevance score and source metadata.
    """

    # ---------------------------------------------------------
    # 1. Validate the request
    # ---------------------------------------------------------

    if not isinstance(query, str) or not query.strip():
        raise ValueError("The query cannot be empty.")

    if not isinstance(top_k, int) or isinstance(top_k, bool) or top_k < 1:
        raise ValueError("top_k must be a positive integer.")

    if top_k > 50:
        raise ValueError("top_k cannot exceed 50.")

    if department is not None and (
        not isinstance(department, str) or not department.strip()
    ):
        raise ValueError("department must be a non-empty string.")

    if document_type is not None and (
        not isinstance(document_type, str) or not document_type.strip()
    ):
        raise ValueError("document_type must be a non-empty string.")

    # ---------------------------------------------------------
    # 2. Generate the question embedding
    # ---------------------------------------------------------

    # Reuse the existing embedding module.
    # This ensures the question uses the same model as ingestion.
    query_embedding = embed_text(query.strip())

    if query_embedding is None:
        raise ValueError(
            "Question embedding generation returned no vector."
        )

    query_vector = _vector_to_sql(query_embedding)

    # ---------------------------------------------------------
    # 3. Build optional SQL filters and parameters
    # ---------------------------------------------------------

    conditions: list[str] = []

    # SQL placeholders must receive parameters in exactly
    # the same order in which they appear in the SQL statement.
    parameters: list[Any] = [
        query_vector,             # SELECT similarity calculation
        EMBEDDING_MODEL,          # Document version model
        EMBEDDING_DIMENSIONS,     # Document version dimensions
        EMBEDDING_MODEL,          # Child chunk model
    ]

    if department is not None:
        conditions.append("AND d.department = %s")
        parameters.append(department.strip())

    if document_type is not None:
        conditions.append("AND d.document_type = %s")
        parameters.append(document_type.strip())

    # Add optional conditions to the SQL statement.
    optional_sql = "\n".join(conditions)

    # The query vector is used again in the ORDER BY expression.
    parameters.append(query_vector)

    # ---------------------------------------------------------
    # 4. Construct the semantic retrieval query
    # ---------------------------------------------------------

    # DISTINCT ON ensures each parent section appears only once.
    # The best-matching child chunk represents that parent section.

    sql = f"""
        SELECT DISTINCT ON (p.parent_chunk_id)

            p.parent_chunk_id,
            p.parent_sequence,
            p.section_title,
            p.section_path,
            p.content AS parent_content,
            p.page_start,
            p.page_end,
            p.metadata AS parent_metadata,

            c.child_chunk_id,
            c.child_sequence,
            c.content AS matched_child_content,
            c.page_number AS matched_child_page,
            c.metadata AS child_metadata,

            1 - (c.embedding <=> %s::vector) AS similarity_score,

            d.document_id,
            d.document_name,
            d.document_type,
            d.department,

            v.version_id,
            v.version_number,
            v.file_name,
            v.file_type,
            v.source_uri,
            v.approval_status,
            v.ingestion_status

        FROM rag_child_chunks AS c

        INNER JOIN rag_parent_chunks AS p
            ON p.parent_chunk_id = c.parent_chunk_id

        INNER JOIN rag_document_versions AS v
            ON v.version_id = p.version_id

        INNER JOIN rag_documents AS d
            ON d.document_id = v.document_id

        WHERE
            d.is_active = TRUE
            AND v.is_active = TRUE
            AND v.approval_status = 'approved'
            AND v.ingestion_status = 'completed'
            AND v.embedding_model = %s
            AND v.embedding_dimensions = %s
            AND c.embedding IS NOT NULL
            AND c.embedding_model = %s

            {optional_sql}

        ORDER BY
            p.parent_chunk_id,
            c.embedding <=> %s::vector
    """

    # ---------------------------------------------------------
    # 5. Execute the retrieval query
    # ---------------------------------------------------------

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, parameters)
            rows = cur.fetchall()

    # ---------------------------------------------------------
    # 6. Convert database rows into structured results
    # ---------------------------------------------------------

    results: list[dict[str, Any]] = []

    for row in rows:
        results.append({
            "parent_chunk_id": str(row[0]),
            "parent_sequence": row[1],
            "section_title": row[2],
            "section_path": row[3],
            "parent_content": row[4],
            "page_start": row[5],
            "page_end": row[6],
            "parent_metadata": row[7],

            "matched_child_chunk_id": str(row[8]),
            "matched_child_sequence": row[9],
            "matched_child_content": row[10],
            "matched_child_page": row[11],
            "child_metadata": row[12],

            "similarity_score": float(row[13]),

            "document_id": str(row[14]),
            "document_name": row[15],
            "document_type": row[16],
            "department": row[17],

            "version_id": str(row[18]),
            "version_number": row[19],
            "file_name": row[20],
            "file_type": row[21],
            "source_uri": row[22],
            "approval_status": row[23],
            "ingestion_status": row[24],
        })

    # ---------------------------------------------------------
    # 7. Rank parent sections by relevance
    # ---------------------------------------------------------

    # DISTINCT ON selects the best child match for each parent.
    # Now rank those unique parent sections globally.
    results.sort(
        key=lambda item: item["similarity_score"],
        reverse=True,
    )

    return results[:top_k]
