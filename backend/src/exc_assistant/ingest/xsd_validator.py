"""Structural subset XSD validator for ISO 20022 messages."""

from pathlib import Path

from lxml import etree
from pydantic import BaseModel, ConfigDict

from exc_assistant.ingest.xml_safe import XmlSafetyError, parse_xml_safe

SCHEMA_FILES: dict[str, tuple[str, str]] = {
    "pacs.008": (
        "pacs.008.001.08.subset.xsd",
        "urn:iso:std:iso:20022:tech:xsd:pacs.008.001.08",
    ),
    "pacs.002": (
        "pacs.002.001.10.subset.xsd",
        "urn:iso:std:iso:20022:tech:xsd:pacs.002.001.10",
    ),
    "camt.056": (
        "camt.056.001.08.subset.xsd",
        "urn:iso:std:iso:20022:tech:xsd:camt.056.001.08",
    ),
    "pacs.004": (
        "pacs.004.001.11.subset.xsd",
        "urn:iso:std:iso:20022:tech:xsd:pacs.004.001.11",
    ),
}


class XsdValidationResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    valid: bool
    msg_type: str
    schema_file: str
    errors: tuple[str, ...] = ()


class XsdValidator:
    """Loads bundled subset XSDs once and validates ISO 20022 XML safely."""

    def __init__(self, xsd_dir: Path | str = Path("data/xsd")) -> None:
        self._xsd_dir = Path(xsd_dir)
        self._schemas: dict[str, etree.XMLSchema] = {}

    def _get_schema(self, msg_type: str) -> tuple[etree.XMLSchema, str, str]:
        if msg_type not in SCHEMA_FILES:
            raise ValueError(f"Unsupported ISO 20022 message type: {msg_type}")
        filename, namespace = SCHEMA_FILES[msg_type]
        if msg_type not in self._schemas:
            schema_path = self._xsd_dir / filename
            schema_doc = etree.parse(
                str(schema_path),
                parser=etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False),
            )
            self._schemas[msg_type] = etree.XMLSchema(schema_doc)
        return self._schemas[msg_type], filename, namespace

    def validate(self, raw_xml: str | bytes, msg_type: str) -> XsdValidationResult:
        schema, filename, expected_ns = self._get_schema(msg_type)
        try:
            root = parse_xml_safe(raw_xml)
        except XmlSafetyError as exc:
            return XsdValidationResult(
                valid=False, msg_type=msg_type, schema_file=filename, errors=(str(exc),)
            )

        if not isinstance(root.tag, str):
            return XsdValidationResult(
                valid=False,
                msg_type=msg_type,
                schema_file=filename,
                errors=("Invalid ISO 20022 document root",),
            )
        qname = etree.QName(root)
        if qname.namespace != expected_ns or qname.localname != "Document":
            return XsdValidationResult(
                valid=False,
                msg_type=msg_type,
                schema_file=filename,
                errors=(
                    f"Namespace mismatch: expected {{{expected_ns}}}Document, got root {root.tag}",
                ),
            )

        if schema.validate(root):
            return XsdValidationResult(valid=True, msg_type=msg_type, schema_file=filename)

        errors = tuple(str(err) for err in schema.error_log)
        return XsdValidationResult(
            valid=False, msg_type=msg_type, schema_file=filename, errors=errors
        )
