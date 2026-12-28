"""Runbook retrieval (BM25 local default, pgvector seam) and strict citation validation."""

from exc_assistant.rag.citation_validator import validate_runbook_citation
from exc_assistant.rag.retriever import BM25RunbookRetriever

__all__ = ["BM25RunbookRetriever", "validate_runbook_citation"]
