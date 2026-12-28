"""XXE-safe XML parser rejecting DOCTYPE, ENTITY declarations, and external resolution."""

import re

from lxml import etree


class XmlSafetyError(ValueError):
    """Raised when XML violates safety rules (XXE, DOCTYPE, entity expansion, malformed)."""


_FORBIDDEN_DECL_RE = re.compile(rb"<!\s*(DOCTYPE|ENTITY)\b", re.IGNORECASE)


def parse_xml_safe(raw_xml: str | bytes, *, max_bytes: int = 1_048_576) -> etree._Element:
    """Parse XML securely with entity resolution and network access disabled."""
    data = raw_xml.encode("utf-8") if isinstance(raw_xml, str) else raw_xml
    if len(data) > max_bytes:
        raise XmlSafetyError(f"XML payload exceeds limit ({len(data)} > {max_bytes} bytes)")
    if _FORBIDDEN_DECL_RE.search(data):
        raise XmlSafetyError("Forbidden XML declaration (DOCTYPE/ENTITY) rejected for XXE safety")

    parser = etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        dtd_validation=False,
        load_dtd=False,
        huge_tree=False,
        remove_comments=True,
    )
    try:
        return etree.fromstring(data, parser=parser)
    except etree.XMLSyntaxError as exc:
        raise XmlSafetyError(f"Malformed XML: {exc}") from exc
