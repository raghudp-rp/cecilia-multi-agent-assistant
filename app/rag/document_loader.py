
"""
Document extraction for Cecilia's RAG pipeline.

Supported formats:
- PDF using pypdf
- DOCX using python-docx

Both formats produce ordered content blocks with a common structure.
Section headings are retained as metadata rather than duplicated
inside the extracted content.
"""

from pathlib import Path
from typing import Any
import re

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from pypdf import PdfReader


def _make_block(
    source_file: str,
    file_type: str,
    content: str,
    sequence: int,
    page_number: int | None = None,
    section_title: str | None = None,
    block_type: str = "paragraph",
) -> dict[str, Any]:
    """Create a consistent content block with source metadata."""

    return {
        "source_file": source_file,
        "file_type": file_type,
        "page_number": page_number,
        "section_title": section_title,
        "content": content.strip(),
        "metadata": {
            "sequence": sequence,
            "block_type": block_type,
        },
    }


def _is_pdf_heading(line: str) -> bool:
    """
    Identify likely section headings in extracted PDF text.

    PDFs generally do not expose Word-style heading styles.
    This uses conservative text patterns to identify common
    policy and FAQ section headings.
    """

    text = line.strip()

    if not text or len(text) > 80:
        return False

    # Bullet points and questions are content, not headings.
    if text.startswith(("●", "○", "•", "-", "*")):
        return False

    if text.endswith((".", ":", "?", "!", ";")):
        return False

    # Avoid treating the document title as a policy section.
    if text.lower() in {
        "company policies",
        "company policies & faqs",
    }:
        return False

    # Recognise common section-heading patterns.
    heading_suffixes = (
        "policy",
        "policies",
        "issues",
        "delivery",
        "returns",
        "service",
        "support",
        "warranty",
    )

    return text.lower().endswith(heading_suffixes)


def extract_pdf(file_path: str | Path) -> list[dict[str, Any]]:
    """
    Extract PDF text into ordered content blocks.

    Each non-empty text line becomes a block.
    Likely section headings update the section metadata.
    Page numbers are retained on every content block.
    """

    path = Path(file_path)

    if not path.is_file():
        raise FileNotFoundError(f"PDF file not found: {path}")

    if path.suffix.lower() != ".pdf":
        raise ValueError("Expected a PDF file.")

    reader = PdfReader(str(path))
    blocks = []
    current_section = None

    for page_index, page in enumerate(reader.pages):
        page_text = (page.extract_text() or "").strip()

        if not page_text:
            continue

        # Process each extracted line in its original order.
        for raw_line in page_text.splitlines():
            line = re.sub(r"\s+", " ", raw_line).strip()

            if not line:
                continue

            # A heading applies to subsequent content blocks,
            # including content that continues onto another page.
            if _is_pdf_heading(line):
                current_section = line
                continue

            blocks.append(
                _make_block(
                    source_file=path.name,
                    file_type="pdf",
                    content=line,
                    sequence=len(blocks) + 1,
                    page_number=page_index + 1,
                    section_title=current_section,
                    block_type="paragraph",
                )
            )

    if not blocks:
        raise ValueError(
            f"No extractable text found in PDF: {path.name}. "
            "Scanned PDFs are not supported because OCR is not used."
        )

    return blocks


def extract_docx(file_path: str | Path) -> list[dict[str, Any]]:
    """
    Extract paragraphs and tables from a DOCX in document order.

    Word heading styles identify section boundaries.
    Physical page numbers are not reliably available through
    python-docx and are therefore left as None.
    """

    path = Path(file_path)

    if not path.is_file():
        raise FileNotFoundError(f"Word document not found: {path}")

    if path.suffix.lower() != ".docx":
        raise ValueError("Expected a DOCX file.")

    document = Document(str(path))
    blocks = []
    current_section = None

    for element in document.element.body.iterchildren():

        if element.tag.endswith("}p"):
            paragraph = Paragraph(element, document)
            text = paragraph.text.strip()

            if not text:
                continue

            style_name = paragraph.style.name if paragraph.style else ""

            if style_name.startswith("Heading"):
                current_section = text
                continue

            blocks.append(
                _make_block(
                    source_file=path.name,
                    file_type="docx",
                    content=text,
                    sequence=len(blocks) + 1,
                    section_title=current_section,
                    block_type="paragraph",
                )
            )

        elif element.tag.endswith("}tbl"):
            table = Table(element, document)
            rows = []

            for row in table.rows:
                cells = [
                    cell.text.strip().replace("\n", " ")
                    for cell in row.cells
                ]
                rows.append(" | ".join(cells))

            table_text = "\n".join(rows).strip()

            if not table_text:
                continue

            blocks.append(
                _make_block(
                    source_file=path.name,
                    file_type="docx",
                    content=table_text,
                    sequence=len(blocks) + 1,
                    section_title=current_section,
                    block_type="table",
                )
            )

    return blocks


def extract_document(file_path: str | Path) -> list[dict[str, Any]]:
    """Select the appropriate extraction method by file extension."""

    path = Path(file_path)
    extension = path.suffix.lower()

    if extension == ".pdf":
        return extract_pdf(path)

    if extension == ".docx":
        return extract_docx(path)

    raise ValueError(
        f"Unsupported document format: {extension}. "
        "Supported formats are PDF and DOCX."
    )
