"""Ingestion, XXE-safe XML parsing, XSD/MT validation, and canonicalization."""

from exc_assistant.ingest.canonicalizer import canonicalize_attachments, sha256_text
from exc_assistant.ingest.iso20022_parser import parse_iso20022_message
from exc_assistant.ingest.mt_parser import parse_mt_message, validate_mt_message
from exc_assistant.ingest.xml_safe import XmlSafetyError, parse_xml_safe
from exc_assistant.ingest.xsd_validator import XsdValidationResult, XsdValidator

__all__ = [
    "XmlSafetyError",
    "XsdValidationResult",
    "XsdValidator",
    "canonicalize_attachments",
    "parse_iso20022_message",
    "parse_mt_message",
    "parse_xml_safe",
    "sha256_text",
    "validate_mt_message",
]
