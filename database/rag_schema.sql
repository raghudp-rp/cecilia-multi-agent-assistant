-- CECILIA RAG DOCUMENT REPOSITORY
-- Schema version: 1.0
-- PostgreSQL 17 / public schema
-- Embeddings: text-embedding-3-small, vector(1536), cosine distance
--
-- Run as a database administrator or schema-owner role.
-- Apply application-role grants separately. Do not make cecilia_app
-- a superuser. This file is separate from database/schema.sql.

CREATE EXTENSION IF NOT EXISTS vector;

-- 1. Logical document identity
CREATE TABLE IF NOT EXISTS rag_documents (
    document_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_name TEXT NOT NULL,
    document_type TEXT NOT NULL,
    description TEXT,
    department TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_rag_document_name
        CHECK (length(btrim(document_name)) > 0),
    CONSTRAINT chk_rag_document_type
        CHECK (length(btrim(document_type)) > 0)
);

-- 2. Uploaded document versions and lifecycle governance
CREATE TABLE IF NOT EXISTS rag_document_versions (
    version_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL
        REFERENCES rag_documents(document_id) ON DELETE CASCADE,
    version_number INTEGER NOT NULL,
    file_name TEXT NOT NULL,
    file_type TEXT NOT NULL,
    file_checksum TEXT,
    source_uri TEXT,
    ingestion_status TEXT NOT NULL DEFAULT 'pending',
    approval_status TEXT NOT NULL DEFAULT 'pending',
    is_active BOOLEAN NOT NULL DEFAULT FALSE,
    embedding_model VARCHAR(128) NOT NULL DEFAULT 'text-embedding-3-small',
    embedding_dimensions INTEGER NOT NULL DEFAULT 1536,
    total_parent_chunks INTEGER NOT NULL DEFAULT 0,
    total_child_chunks INTEGER NOT NULL DEFAULT 0,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ingested_at TIMESTAMPTZ,

    CONSTRAINT uq_rag_document_version
        UNIQUE (document_id, version_number),
    CONSTRAINT chk_rag_version_number
        CHECK (version_number >= 1),
    CONSTRAINT chk_rag_ingestion_status
        CHECK (ingestion_status IN (
            'pending', 'processing', 'completed', 'failed'
        )),
    CONSTRAINT chk_rag_approval_status
        CHECK (approval_status IN ('pending', 'approved', 'rejected')),
    CONSTRAINT chk_rag_embedding_dimensions
        CHECK (embedding_dimensions = 1536),
    CONSTRAINT chk_rag_active_requires_approval
        CHECK (
            is_active = FALSE
            OR (
                approval_status = 'approved'
                AND ingestion_status = 'completed'
            )
        ),
    CONSTRAINT chk_rag_version_file_name
        CHECK (length(btrim(file_name)) > 0),
    CONSTRAINT chk_rag_version_file_type
        CHECK (length(btrim(file_type)) > 0),
    CONSTRAINT chk_rag_version_parent_count
        CHECK (total_parent_chunks >= 0),
    CONSTRAINT chk_rag_version_child_count
        CHECK (total_child_chunks >= 0)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_rag_one_active_version
    ON rag_document_versions(document_id)
    WHERE is_active = TRUE;

CREATE UNIQUE INDEX IF NOT EXISTS uq_rag_document_checksum
    ON rag_document_versions(document_id, file_checksum)
    WHERE file_checksum IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_rag_versions_document
    ON rag_document_versions(document_id, version_number DESC);

CREATE INDEX IF NOT EXISTS idx_rag_versions_eligibility
    ON rag_document_versions(approval_status, ingestion_status, is_active);

-- 3. Larger contextual parent sections
CREATE TABLE IF NOT EXISTS rag_parent_chunks (
    parent_chunk_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    version_id UUID NOT NULL
        REFERENCES rag_document_versions(version_id) ON DELETE CASCADE,
    parent_sequence INTEGER NOT NULL,
    section_title TEXT,
    section_path TEXT,
    content TEXT NOT NULL,
    page_start INTEGER,
    page_end INTEGER,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_rag_parent_sequence
        UNIQUE (version_id, parent_sequence),
    CONSTRAINT chk_rag_parent_sequence
        CHECK (parent_sequence >= 1),
    CONSTRAINT chk_rag_parent_content
        CHECK (length(btrim(content)) > 0),
    CONSTRAINT chk_rag_parent_page_range
        CHECK (
            (page_start IS NULL OR page_start >= 1)
            AND (page_end IS NULL OR page_end >= 1)
            AND (
                page_start IS NULL
                OR page_end IS NULL
                OR page_end >= page_start
            )
        )
);

CREATE INDEX IF NOT EXISTS idx_rag_parent_version
    ON rag_parent_chunks(version_id, parent_sequence);

-- 4. Smaller retrieval passages and their pgvector embeddings
CREATE TABLE IF NOT EXISTS rag_child_chunks (
    child_chunk_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    parent_chunk_id UUID NOT NULL
        REFERENCES rag_parent_chunks(parent_chunk_id) ON DELETE CASCADE,
    child_sequence INTEGER NOT NULL,
    content TEXT NOT NULL,
    token_count INTEGER NOT NULL,
    embedding VECTOR(1536),
    embedding_model VARCHAR(128) NOT NULL DEFAULT 'text-embedding-3-small',
    page_number INTEGER,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_rag_child_sequence
        UNIQUE (parent_chunk_id, child_sequence),
    CONSTRAINT chk_rag_child_content
        CHECK (length(btrim(content)) > 0),
    CONSTRAINT chk_rag_child_sequence
        CHECK (child_sequence >= 1),
    CONSTRAINT chk_rag_child_token_count
        CHECK (token_count >= 0),
    CONSTRAINT chk_rag_child_page_number
        CHECK (page_number IS NULL OR page_number >= 1)
);

CREATE INDEX IF NOT EXISTS idx_rag_child_parent
    ON rag_child_chunks(parent_chunk_id, child_sequence);

CREATE INDEX IF NOT EXISTS idx_rag_child_embedding
    ON rag_child_chunks
    USING hnsw (embedding vector_cosine_ops)
    WHERE embedding IS NOT NULL;

-- Application permissions are intentionally not granted here.
-- Configure least-privilege grants after confirming the target role.
--
-- Verification:
-- SELECT table_name
-- FROM information_schema.tables
-- WHERE table_schema = 'public'
--   AND table_name IN (
--     'rag_documents', 'rag_document_versions',
--     'rag_parent_chunks', 'rag_child_chunks'
--   )
-- ORDER BY table_name;
--
-- SELECT extname, extversion
-- FROM pg_extension
-- WHERE extname = 'vector';
