
"""
Format-neutral parent-child chunking for Cecilia's RAG pipeline.

Both PDF and DOCX documents follow the same process:
- Group consecutive extracted blocks by logical section.
- Create one parent chunk per section.
- Split each parent into smaller child passages.
- Preserve source, section and page metadata.

PDF sections can span multiple pages without being split
into separate parents.
"""

from math import ceil
from typing import Any

from langchain_text_splitters import RecursiveCharacterTextSplitter


# Approximately 4 characters per token for ordinary English text.
CHUNK_SIZE = 2000       # Approximately 500 tokens
CHUNK_OVERLAP = 200     # Approximately 50 tokens


# Prefer natural paragraph and line boundaries when splitting.
text_splitter = RecursiveCharacterTextSplitter(
    chunk_size=CHUNK_SIZE,
    chunk_overlap=CHUNK_OVERLAP,
    separators=["\n\n", "\n", " ", ""],
    length_function=len,
)


def _approx_token_count(text: str) -> int:
    """Estimate token count for reporting and diagnostics."""

    return ceil(len(text) / 4)


def create_parent_chunks(
    blocks: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    Group consecutive extracted blocks by logical section.

    The same logic applies to PDF and DOCX.
    All page numbers contributing to a parent are retained.
    """

    if not blocks:
        return []

    parents = []
    current_group = []
    current_key = None

    def save_group(group: list[dict[str, Any]]) -> None:
        """Convert a group of extracted blocks into one parent chunk."""

        if not group:
            return

        content = "\n\n".join(
            block["content"].strip()
            for block in group
            if block.get("content", "").strip()
        ).strip()

        if not content:
            return

        first = group[0]

        # Preserve every distinct page contributing to this parent.
        page_numbers = sorted({
            block["page_number"]
            for block in group
            if block.get("page_number") is not None
        })

        parents.append({
            "parent_id": f"P{len(parents) + 1:04d}",
            "source_file": first["source_file"],
            "file_type": first["file_type"],
            "section_title": first.get("section_title"),
            "page_number": (
                page_numbers[0] if len(page_numbers) == 1 else None
            ),
            "page_numbers": page_numbers,
            "source_sequence_start": min(
                block["metadata"]["sequence"] for block in group
            ),
            "source_sequence_end": max(
                block["metadata"]["sequence"] for block in group
            ),
            "content": content,
            "metadata": {
                "block_count": len(group),
                "approx_tokens": _approx_token_count(content),
            },
        })

    for block in blocks:

        # Grouping depends on source and section, not file format.
        key = (
            block["source_file"],
            block.get("section_title"),
        )

        # A change of section starts a new parent.
        if current_group and key != current_key:
            save_group(current_group)
            current_group = []

        current_group.append(block)
        current_key = key

    # Save the final group.
    save_group(current_group)

    return parents


def create_child_chunks(
    parents: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """
    Split parent chunks into smaller child passages.

    Each child retains its parent ID and source metadata.
    """

    children = []

    for parent in parents:
        passages = text_splitter.split_text(parent["content"])

        for child_sequence, passage in enumerate(passages, start=1):
            if not passage.strip():
                continue

            children.append({
                "child_id": (
                    f"{parent['parent_id']}-C{child_sequence:03d}"
                ),
                "parent_id": parent["parent_id"],
                "source_file": parent["source_file"],
                "file_type": parent["file_type"],
                "section_title": parent["section_title"],
                "page_number": parent["page_number"],
                "page_numbers": parent["page_numbers"],
                "content": passage,
                "metadata": {
                    "child_sequence": child_sequence,
                    "character_count": len(passage),
                    "approx_tokens": _approx_token_count(passage),
                },
            })

    return children


def chunk_document(
    blocks: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    """Run the complete parent-child chunking process."""

    parents = create_parent_chunks(blocks)
    children = create_child_chunks(parents)

    return {
        "parents": parents,
        "children": children,
    }
